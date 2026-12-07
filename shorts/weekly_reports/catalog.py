"""New York local times. Keys are also stable edition/receipt prefixes."""
REPORTS = {
    "thursday-team-xg": (3, 7, "xG", "Team xG by position"),
    "thursday-defcon": (3, 13, "DEFCON", "Defensive contribution"),
    "thursday-game-state": (3, 19, "GAME_STATE", "Team game state"),
    "friday-chips": (4, 7, "CHIP_STRATEGY", "Chip strategy"),
    "friday-opponent-exploit": (4, 13, "OPPONENT_EXPLOIT", "Opponent exploit"),
}

# Activation follows individual production-path verification.
ACTIVE = ("thursday-team-xg", "thursday-defcon", "thursday-game-state", "friday-chips", "friday-opponent-exploit")
