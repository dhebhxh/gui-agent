from dispatcher import ActionDispatcher

dispatcher = ActionDispatcher()
dispatcher.dispatch({
    "type": "left_single_click",
    "x": 1378,
    "y": 1056,
    "modifiers": [],
})
dispatcher.dispatch({
    "type": "right_single_click",
    "x": 400,
    "y": 560,
    "modifiers": ["ctrl"],
})