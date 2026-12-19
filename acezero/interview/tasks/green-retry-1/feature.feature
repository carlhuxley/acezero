Feature: Word counts

  # top_words(text, n) gives the n most frequent words, lowercased, as
  # (word, count) pairs: most frequent first, and words with the same count
  # in alphabetical order.

  Scenario: Ties are broken alphabetically
    Then top_words("zeta zeta alpha alpha beta", 2) == [("alpha", 2), ("zeta", 2)]
    And top_words("b a c b", 3) == [("b", 2), ("a", 1), ("c", 1)]
