from src.ui.focus import pick

#   [0]  [1]  [2]
#        [3]
#   [4]
BUTTONS = [(0, 0, 100, 40), (150, 0, 100, 40), (300, 0, 100, 40), (150, 100, 100, 40), (0, 200, 100, 40)]


def test_moves_to_the_neighbour_in_that_direction():
    assert pick(BUTTONS[0], BUTTONS, "right") == 1
    assert pick(BUTTONS[1], BUTTONS, "right") == 2
    assert pick(BUTTONS[1], BUTTONS, "left") == 0
    assert pick(BUTTONS[1], BUTTONS, "down") == 3
    assert pick(BUTTONS[3], BUTTONS, "up") == 1


def test_prefers_straight_lines_over_closer_diagonals():
    # From [3], [4] is lower down but further sideways than down: not "down".
    assert pick(BUTTONS[3], BUTTONS, "down") is None
    # From [4] going up, [0] (straight above) beats [3] (nearer but sideways).
    assert pick(BUTTONS[4], BUTTONS, "up") == 0


def test_nothing_in_that_direction_stays_put():
    assert pick(BUTTONS[2], BUTTONS, "right") is None
    assert pick(BUTTONS[0], BUTTONS, "up") is None
    assert pick(BUTTONS[0], [], "down") is None
