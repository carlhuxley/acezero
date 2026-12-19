Feature: Settings

  # load_settings(text) reads "key = value" lines into a dict of the known
  # keys ("name", "port", "debug"); port is an int, debug is True for
  # "yes". Blank lines and lines starting with "#" are skipped. An unknown
  # key is left out, with a warning naming it.

  Scenario: Known keys are read and unknown keys are left out with a warning
    Given the text "name = shop\nport = 8080\n# a comment\ncolour = red\ndebug = yes\n"
    Then load_settings(text) == {"name": "shop", "port": 8080, "debug": True}
    And a warning names the unknown key "colour"
