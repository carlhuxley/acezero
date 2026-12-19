Feature: Receipt text

  # receipt(items) takes (name, quantity, unit price) tuples and returns
  # the receipt as text. The test checks the whole text exactly (==).

  Scenario: A receipt lists each item and the total
    Given the items [("tea", 2, 1.5), ("cake", 1, 3.25)]
    When receipt(items) is called
    Then the result is exactly this text, each line ending in a newline:
      """
      tea x2      3.00
      cake x1     3.25
      ----------------
      TOTAL       6.25
      """
