Feature: Overdrafts

  # An account opened with overdraft=N may be withdrawn down to -N. Fees
  # still never take the balance below zero.

  Scenario: A withdrawal may use the overdraft but no more
    Given an account opened with overdraft=100 holding 50
    Then withdrawing 120 leaves -70
    And withdrawing 31 more raises ValueError "insufficient funds"
