Feature: Absolute zero

  # Every temperature converter refuses a value below absolute zero.
  # kelvin_to_celsius does not yet: it must refuse a value below 0 with
  # ValueError("kelvin cannot be below 0").

  Scenario: A temperature below absolute zero is refused
    Then celsius_to_fahrenheit(-300) raises ValueError
    And kelvin_to_celsius(-1) raises ValueError "kelvin cannot be below 0"
