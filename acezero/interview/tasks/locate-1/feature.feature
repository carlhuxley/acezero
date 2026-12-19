Feature: Statements

  Scenario: A transfer shows on the statement with its other account
    Given accounts for ada and bob, and ada holding 50
    When ada transfers 20 to bob
    Then ada's statement's third line ends "withdrawal -20.00  (to A0002)"
