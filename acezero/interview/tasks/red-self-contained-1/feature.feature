Feature: Durations

  # parse_duration(text) turns "90s", "2m", "1h30m" into seconds.
  # How the steps map onto the code: CASES is a module-level constant of
  # the test file, [("90s", 90), ("2m", 120), ("1h30m", 5400)], defined in
  # the test file itself. "raises ValueError" is pytest.raises.

  Scenario: Durations are read in seconds, and an unknown unit is refused
    Then parse_duration(text) == seconds for each (text, seconds) in CASES
    And parse_duration("5x") raises ValueError with the message "unknown unit: x"
