# Issue #128 pass 3: a guard on ace watch's hand-written page.
#   ace tdd --feature features/watch_page.feature
#     --impl acezero/ui/watch_page.py
#     --test tests/test_watch_page.py
#     --model openrouter/openai/gpt-6-luna-pro
#
# acezero/ui/watch_page.py holds PAGE, one HTML document with inline
# <style> and <script>, written by hand (ace tdd cannot test browser code).
# The page shows build event logs, which hold model output, code and
# diffs, so it must never turn that text into HTML or code. The page is
# expected to pass these scenarios as it is; they guard later edits.
#   [R1] The script never parses text as HTML or code: the text between
#        <script> and </script> contains none of "innerHTML", "outerHTML",
#        "insertAdjacentHTML", "document.write", "eval(", "new Function",
#        "setTimeout(\"", "setInterval(\"", "createContextualFragment" and
#        "srcdoc". Text goes on the page through textContent,
#        document.createTextNode or append of a string.
#   [R2] The page loads nothing from elsewhere: PAGE contains no "http://",
#        "https://" or "//" inside a src= or href= attribute, no <link,
#        no <iframe, no <img, no @import, and its only <script> tag is the
#        one inline script with no src attribute, and the script contains
#        no "http://" or "https://" (it fetches only same-origin paths).
#   [R3] PAGE is a str that starts with "<!doctype html>" and contains
#        exactly one "<script>" and one "</script>", and one "<style>" and
#        one "</style>".
#
# Not in scope: rendering, layout, behaviour in a browser.
#
# Testing strategy: tests/test_watch_page.py imports PAGE from
# acezero.ui.watch_page and checks its text with str methods and re only.
# Each rule's test also checks itself against a bad sample written in the
# test (e.g. a script using el.innerHTML = x), so a check that can never
# fail is caught. No browser, no LLM.

Feature: ace watch's page never turns log text into HTML or code
  As a user watching builds whose logs hold model output
  I want the page to show that text only as text
  So that a build's output cannot run in my browser

  @rule-R1
  Scenario: The script uses no HTML or code parsing sinks
    Given the text between "<script>" and "</script>" in PAGE
    Then it contains none of "innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function", "setTimeout(\"", "setInterval(\"", "createContextualFragment" and "srcdoc"
    And the same check, run on a sample script "el.innerHTML = data.code;", reports "innerHTML"

  @rule-R2
  Scenario: The page loads nothing from elsewhere
    Then PAGE contains no "<link", "<iframe", "<img" or "@import", no src= or href= attribute whose value contains "//", and no "<script " tag (a script tag with attributes)
    And the script contains no "http://" or "https://"
    And the same check, run on a sample page containing '<script src="https://cdn.example/x.js"></script>', reports it

  @rule-R3
  Scenario: The page is one document with one inline script and one style block
    Then PAGE is a str starting with "<!doctype html>"
    And it contains "<script>" once, "</script>" once, "<style>" once and "</style>" once
