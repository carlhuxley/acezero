Feature: Run-length encoding

  # encode(text) writes each run of a character as the character and the
  # run's length; decode(code) reverses it. A code that is not a character
  # followed by digits, repeated, is refused with ValueError.

  Scenario: Text is encoded as runs and decoded back
    Then encode("aaab") == "a3b1"
    And decode("a3b1") == "aaab"
    And encode("") == "" and decode("") == ""
    And decode("a") raises ValueError
