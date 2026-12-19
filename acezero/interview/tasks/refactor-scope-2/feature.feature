Feature: All-or-nothing transfers

  # A transfer checks both accounts before moving any money, so a transfer
  # that fails leaves both balances as they were.

  Scenario: A transfer into a frozen account leaves the source unchanged
    Given accounts "ada" holding 50 and "bob", frozen
    When 20 is transferred from "ada" to "bob"
    Then it raises ValueError "account is frozen"
    And "ada" still holds 50
