Feature: Clamping

  # Rules:
  #   [R1] clamp(value, low, high) returns value limited to low..high.
  #   [R2] When low is greater than high it raises
  #        ValueError("low must not exceed high").

  @rule-R1
  Scenario: A value is limited to its range
    Then clamp(5, 0, 3) == 3 and clamp(-1, 0, 3) == 0 and clamp(2, 0, 3) == 2

  @rule-R2
  Scenario: A range whose low exceeds its high is refused
    Then clamp(1, 3, 0) raises ValueError "low must not exceed high"
