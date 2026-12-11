"""技能库：加载、校验、检索 SKILL.md。

技能文件是带 YAML frontmatter 的 Markdown，例如：

    ---
    name: windows-task-manager
    description: 在 Windows 10/11 中打开任务管理器。
    os: [windows]
    apps: ["任务管理器", "Task Manager"]
    triggers:
      goal_keywords: [任务管理器, 结束进程]
      goal_patterns: ["(结束|关闭).*(进程|任务)"]
    ---

    ## 推荐做法
    ...

本模块只负责“读技能”和“算匹配分数”，不调用 VLM，也不依赖 LangGraph。
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Optional, Sequence

import yaml

logger = logging.getLogger(__name__)

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)

DEFAULT_SKILLS_DIR = Path(__file__).resolve().parent.parent / "skills"

RECOMMENDED_BODY_CHARS = 600
MAX_BODY_CHARS = 1200
STALE_AFTER_DAYS = 180

VALID_OS = {"windows", "macos", "linux"}
VALID_RISK = {"low", "medium", "high"}


@dataclass(frozen=True)
class Skill:
    """一条技能。body 是 frontmatter 之后的 Markdown 正文。"""

    name: str
    description: str
    body: str
    path: Path
    version: int = 1
    priority: int = 50
    risk: str = "low"
    os: tuple[str, ...] = ()
    apps: tuple[str, ...] = ()
    goal_keywords: tuple[str, ...] = ()
    goal_patterns: tuple[str, ...] = ()
    screen_keywords: tuple[str, ...] = ()
    exclude_keywords: tuple[str, ...] = ()
    last_verified: Optional[date] = None


@dataclass(frozen=True)
class SkillMatch:
    """一次检索结果。score 越高越相关，reasons 用于日志/调试。"""

    score: int
    skill: Skill
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class ValidationIssue:
    level: str  # "error" | "warning"
    skill: str
    message: str

    def __str__(self) -> str:
        return f"[{self.level.upper()}] {self.skill}: {self.message}"


def resolve_skills_dir(value: Optional[str] = None) -> Path:
    """把配置里的相对路径解析到仓库根目录下的 skills/。"""
    if not value:
        return DEFAULT_SKILLS_DIR
    path = Path(value).expanduser()
    if path.is_absolute():
        return path.resolve()
    return (Path(__file__).resolve().parent.parent / path).resolve()


class SkillRegistry:
    """技能注册表。

    默认在每次检索前检查文件 mtime，发生变化就自动重载，因此新增/修改
    SKILL.md 后不需要重启 Agent。
    """

    def __init__(self, root: Optional[Path] = None, auto_reload: bool = True):
        self.root = Path(root).expanduser().resolve() if root else DEFAULT_SKILLS_DIR
        self.auto_reload = auto_reload
        self._skills: list[Skill] = []
        self._by_name: dict[str, Skill] = {}
        self._errors: list[str] = []
        self._warnings: list[str] = []
        self._signature: tuple = ()
        self.reload()

    # ------------------------------------------------------------------
    # 基础属性
    # ------------------------------------------------------------------
    @property
    def skills(self) -> list[Skill]:
        return list(self._skills)

    @property
    def errors(self) -> list[str]:
        return list(self._errors)

    @property
    def warnings(self) -> list[str]:
        return list(self._warnings)

    def get(self, name: str) -> Optional[Skill]:
        self._maybe_reload()
        return self._by_name.get(name)

    # ------------------------------------------------------------------
    # 加载 / 热更新
    # ------------------------------------------------------------------
    def _scan_signature(self) -> tuple:
        if not self.root.exists():
            return ()
        entries = []
        for path in sorted(self.root.rglob("SKILL.md")):
            try:
                stat = path.stat()
            except OSError:
                continue
            entries.append((str(path), stat.st_mtime_ns, stat.st_size))
        return tuple(entries)

    def _maybe_reload(self) -> None:
        if not self.auto_reload:
            return
        if self._scan_signature() != self._signature:
            self.reload()

    def reload(self) -> None:
        signature = self._scan_signature()

        self._skills = []
        self._by_name = {}
        self._errors = []
        self._warnings = []

        if not self.root.exists():
            logger.warning("skills dir not found: %s", self.root)
            self._signature = signature
            return

        for path in sorted(self.root.rglob("SKILL.md")):
            try:
                skill = self._parse(path)
            except Exception as exc:
                message = f"{path}: {exc}"
                self._errors.append(message)
                logger.warning("skip invalid skill | path=%s error=%s", path, exc)
                continue

            if skill.name in self._by_name:
                message = (
                    f"duplicate skill name {skill.name!r}: "
                    f"{skill.path} conflicts with {self._by_name[skill.name].path}"
                )
                self._errors.append(message)
                logger.warning("%s", message)
                continue

            self._by_name[skill.name] = skill
            self._skills.append(skill)
            self._collect_warnings(skill)

        self._signature = signature
        logger.info(
            "skills loaded | count=%d root=%s errors=%d warnings=%d",
            len(self._skills),
            self.root,
            len(self._errors),
            len(self._warnings),
        )

    def _collect_warnings(self, skill: Skill) -> None:
        if len(skill.body) > RECOMMENDED_BODY_CHARS:
            self._warnings.append(
                f"{skill.name}: body is {len(skill.body)} chars "
                f"(recommended <= {RECOMMENDED_BODY_CHARS})"
            )
        if len(skill.description) > 120:
            self._warnings.append(
                f"{skill.name}: description is {len(skill.description)} chars "
                "(recommended <= 120)"
            )
        if skill.last_verified:
            age = (date.today() - skill.last_verified).days
            if age > STALE_AFTER_DAYS:
                self._warnings.append(
                    f"{skill.name}: last_verified is {age} days old "
                    f"(> {STALE_AFTER_DAYS}); re-check the UI"
                )
        if skill.path.parent.name != skill.name and not skill.name.endswith(
            "-" + skill.path.parent.name
        ):
            self._warnings.append(
                f"{skill.name}: folder name {skill.path.parent.name!r} "
                "does not match skill name"
            )

    def _parse(self, path: Path) -> Skill:
        text = path.read_text(encoding="utf-8-sig")
        match = FRONTMATTER_RE.match(text)
        if not match:
            raise ValueError("missing YAML frontmatter")

        try:
            meta = yaml.safe_load(match.group(1)) or {}
        except yaml.YAMLError as exc:
            raise ValueError(f"invalid YAML frontmatter: {exc}") from exc

        if not isinstance(meta, dict):
            raise ValueError("frontmatter must be a mapping")

        name = str(meta.get("name") or "").strip()
        if not NAME_RE.match(name):
            raise ValueError(
                f"invalid name {name!r}; use lowercase kebab-case "
                "(2-64 chars, letters/digits/hyphens)"
            )

        description = str(meta.get("description") or "").strip()
        if not description:
            raise ValueError("description is required")
        if len(description) > 200:
            raise ValueError("description is too long (max 200 chars)")

        body = text[match.end():].strip()
        if not body:
            raise ValueError("body is empty")
        if len(body) > MAX_BODY_CHARS:
            raise ValueError(
                f"body is too long ({len(body)} chars, max {MAX_BODY_CHARS})"
            )

        version = _as_int(meta.get("version"), "version", default=1, minimum=1)
        priority = _as_int(
            meta.get("priority"), "priority", default=50, minimum=0, maximum=100
        )

        risk = str(meta.get("risk") or "low").strip().lower()
        if risk not in VALID_RISK:
            raise ValueError(f"invalid risk {risk!r}; expected one of {sorted(VALID_RISK)}")

        os_values = tuple(item.lower() for item in _as_str_list(meta.get("os"), "os"))
        for value in os_values:
            if value not in VALID_OS:
                raise ValueError(
                    f"invalid os value {value!r}; expected one of {sorted(VALID_OS)}"
                )

        triggers = meta.get("triggers") or {}
        if not isinstance(triggers, dict):
            raise ValueError("triggers must be a mapping")

        goal_patterns = _as_str_list(triggers.get("goal_patterns"), "triggers.goal_patterns")
        for pattern in goal_patterns:
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValueError(f"invalid goal_pattern {pattern!r}: {exc}") from exc

        return Skill(
            name=name,
            description=description,
            body=body,
            path=path,
            version=version,
            priority=priority,
            risk=risk,
            os=os_values,
            apps=_as_str_list(meta.get("apps"), "apps"),
            goal_keywords=_as_str_list(
                triggers.get("goal_keywords"), "triggers.goal_keywords"
            ),
            goal_patterns=goal_patterns,
            screen_keywords=_as_str_list(
                triggers.get("screen_keywords"), "triggers.screen_keywords"
            ),
            exclude_keywords=_as_str_list(
                triggers.get("exclude_keywords"), "triggers.exclude_keywords"
            ),
            last_verified=_as_date(meta.get("last_verified"), "last_verified"),
        )

    # ------------------------------------------------------------------
    # 检索
    # ------------------------------------------------------------------
    def _score(
        self,
        skill: Skill,
        goal: str,
        window: dict,
        screen_state: str,
    ) -> tuple[int, tuple[str, ...]]:
        goal_l = str(goal or "").lower()
        screen_l = str(screen_state or "").lower()
        title_l = str((window or {}).get("title") or "").lower()
        os_l = str((window or {}).get("os") or "").lower()

        # OS 过滤用目标机的 OS；如果拿不到（window_info 为空），不要过滤。
        if skill.os and os_l and not any(value in os_l for value in skill.os):
            return 0, ("os-mismatch",)

        for keyword in skill.exclude_keywords:
            keyword_l = keyword.lower()
            if keyword_l in goal_l or keyword_l in screen_l or keyword_l in title_l:
                return 0, (f"exclude:{keyword}",)

        score = 0
        reasons: list[str] = []

        for keyword in skill.goal_keywords:
            if keyword.lower() in goal_l:
                score += 3
                reasons.append(f"goal:{keyword}")

        for pattern in skill.goal_patterns:
            try:
                if re.search(pattern, str(goal or ""), re.IGNORECASE):
                    score += 6
                    reasons.append(f"pattern:{pattern}")
            except re.error:
                # 解析阶段已经校验过；这里只是防御。
                logger.warning("invalid pattern | skill=%s pattern=%r", skill.name, pattern)

        for app in skill.apps:
            if app.lower() in title_l:
                score += 4
                reasons.append(f"app:{app}")
                # apps 是同一应用的别名，不重复叠加。
                break

        for keyword in skill.screen_keywords:
            if keyword.lower() in screen_l:
                score += 2
                reasons.append(f"screen:{keyword}")

        # 窗口标题只作为加分项：如果没有任何目标/屏幕文本信号，
        # 仅凭“当前打开了 Chrome/Excel”不应该注入一条具体操作技能。
        has_text_signal = any(
            reason.startswith(("goal:", "pattern:", "screen:"))
            for reason in reasons
        )
        if not has_text_signal:
            score = min(score, 2)

        return score, tuple(reasons)

    def match_all(
        self,
        goal: str,
        window: Optional[dict] = None,
        screen_state: Optional[str] = None,
    ) -> list[SkillMatch]:
        """返回所有 score > 0 的技能，按 (score, priority) 降序。"""
        self._maybe_reload()

        window = window or {}
        if not isinstance(window, dict):
            window = {}
        screen_state = screen_state or ""

        matches = []
        for skill in self._skills:
            score, reasons = self._score(skill, goal or "", window, screen_state)
            if score > 0:
                matches.append(SkillMatch(score=score, skill=skill, reasons=reasons))

        matches.sort(key=lambda item: (item.score, item.skill.priority), reverse=True)
        return matches

    def match(
        self,
        goal: str,
        window: Optional[dict] = None,
        screen_state: Optional[str] = None,
        min_score: int = 0,
        limit: Optional[int] = None,
    ) -> list[SkillMatch]:
        matches = [
            item
            for item in self.match_all(goal, window, screen_state)
            if item.score >= min_score
        ]
        return matches[:limit] if limit is not None else matches

    # ------------------------------------------------------------------
    # 校验
    # ------------------------------------------------------------------
    def validate(self) -> list[ValidationIssue]:
        self._maybe_reload()

        issues: list[ValidationIssue] = []

        if not self.root.exists():
            issues.append(
                ValidationIssue("error", "-", f"skills dir not found: {self.root}")
            )

        for message in self._errors:
            issues.append(ValidationIssue("error", "-", message))

        for message in self._warnings:
            issues.append(ValidationIssue("warning", "-", message))

        for skill in self._skills:
            if (
                not skill.goal_keywords
                and not skill.goal_patterns
                and not skill.apps
                and not skill.screen_keywords
            ):
                issues.append(
                    ValidationIssue(
                        "warning",
                        skill.name,
                        "no triggers configured; this skill will never match",
                    )
                )
            if skill.apps and not (
                skill.goal_keywords or skill.goal_patterns or skill.screen_keywords
            ):
                issues.append(
                    ValidationIssue(
                        "warning",
                        skill.name,
                        "only apps configured; app match alone is capped below "
                        "the trigger threshold",
                    )
                )
            if "推荐做法" not in skill.body:
                issues.append(
                    ValidationIssue(
                        "warning", skill.name, "body has no '推荐做法' section"
                    )
                )
            if "成功判据" not in skill.body:
                issues.append(
                    ValidationIssue(
                        "warning", skill.name, "body has no '成功判据' section"
                    )
                )
            if skill.risk == "high":
                issues.append(
                    ValidationIssue(
                        "warning",
                        skill.name,
                        "high-risk skill: make sure the body includes an explicit "
                        "confirmation step",
                    )
                )

        return issues


# ----------------------------------------------------------------------
# 解析辅助
# ----------------------------------------------------------------------
def _as_str_list(value, field_name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{field_name} must be a string or a list of strings")

    result = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (str, int, float)):
            raise ValueError(f"{field_name} contains an invalid item: {item!r}")
        text = str(item).strip()
        if text:
            result.append(text)
    return tuple(result)


def _as_int(
    value,
    field_name: str,
    default: int,
    minimum: Optional[int] = None,
    maximum: Optional[int] = None,
) -> int:
    if value is None:
        result = default
    else:
        if isinstance(value, bool):
            raise ValueError(f"{field_name} must be an integer")
        try:
            result = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field_name} must be an integer") from exc

    if minimum is not None and result < minimum:
        raise ValueError(f"{field_name} must be >= {minimum}")
    if maximum is not None and result > maximum:
        raise ValueError(f"{field_name} must be <= {maximum}")
    return result


def _as_date(value, field_name: str) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError as exc:
            raise ValueError(f"{field_name} must be YYYY-MM-DD") from exc
    raise ValueError(f"{field_name} must be YYYY-MM-DD")


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------
def _match_to_dict(match: SkillMatch) -> dict:
    return {
        "name": match.skill.name,
        "score": match.score,
        "reasons": list(match.reasons),
        "description": match.skill.description,
        "version": match.skill.version,
        "priority": match.skill.priority,
        "path": str(match.skill.path),
    }


def _print_match(match: SkillMatch) -> None:
    reasons = ", ".join(match.reasons) or "-"
    print(f"[{match.score:>3}] {match.skill.name}")
    print(f"      {match.skill.description}")
    print(f"      reasons: {reasons}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="技能库校验与检索工具")
    parser.add_argument("--skills-dir", default=None, help="技能目录（默认仓库根目录/skills）")
    parser.add_argument("--validate", action="store_true", help="校验所有技能")
    parser.add_argument("--list", action="store_true", help="列出所有技能")
    parser.add_argument("--match", metavar="GOAL", help="按目标文本模拟检索")
    parser.add_argument("--window", default="", help="模拟前台窗口标题")
    parser.add_argument("--screen", default="", help="模拟 Verifier 的 screen_state")
    parser.add_argument("--min-score", type=int, default=0, help="只显示 >= 该分数的结果")
    parser.add_argument("--limit", type=int, default=None, help="最多显示多少条")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出检索结果")
    parser.add_argument("--verbose", action="store_true", help="输出加载日志")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )

    registry = SkillRegistry(resolve_skills_dir(args.skills_dir))
    exit_code = 0

    if args.validate:
        issues = registry.validate()
        errors = [issue for issue in issues if issue.level == "error"]
        warnings = [issue for issue in issues if issue.level == "warning"]
        print(
            f"skills: {len(registry.skills)} | "
            f"errors: {len(errors)} | warnings: {len(warnings)}"
        )
        for issue in issues:
            print(issue)
        exit_code = 1 if errors else 0

    if args.list:
        print(f"{'NAME':<32} {'VER':>3} {'PRI':>4} {'RISK':<6} DESCRIPTION")
        for skill in registry.skills:
            print(
                f"{skill.name:<32} {skill.version:>3} {skill.priority:>4} "
                f"{skill.risk:<6} {skill.description}"
            )

    if args.match is not None:
        window = {"title": args.window} if args.window else {}
        matches = registry.match(
            goal=args.match,
            window=window,
            screen_state=args.screen,
            min_score=args.min_score,
            limit=args.limit,
        )
        if args.json:
            print(json.dumps([_match_to_dict(item) for item in matches], ensure_ascii=False, indent=2))
        else:
            print(f"goal: {args.match!r}")
            if args.window:
                print(f"window: {args.window!r}")
            if args.screen:
                print(f"screen: {args.screen!r}")
            print(f"matches: {len(matches)}")
            for match in matches:
                _print_match(match)

    if not (args.validate or args.list or args.match is not None):
        parser.print_help()

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
