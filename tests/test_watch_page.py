# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_watch_page_inline_script_avoids_text_parsing_sinks():
    from acezero.ui.watch_page import PAGE

    script = PAGE.split("<script>", 1)[1].split("</script>", 1)[0]
    sinks = (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
        "eval(",
        "new Function",
        'setTimeout("',
        'setInterval("',
        "createContextualFragment",
        "srcdoc",
    )

    assert all(sink not in script for sink in sinks)

    sample_script = "el.innerHTML = data.code;"
    assert [sink for sink in sinks if sink in sample_script] == ["innerHTML"]


def test_watch_page_blocks_external_resource_loading_and_detects_external_script_sample():
    import re

    from acezero.ui.watch_page import PAGE

    external_reference = re.compile(
        r"""\b(?:src|href)\s*=\s*(?:"[^"]*//[^"]*"|'[^']*//[^']*'|[^\s>]*//[^\s>]*)"""
    )
    script = PAGE.split("<script>", 1)[1].split("</script>", 1)[0]

    assert all(tag not in PAGE for tag in ("<link", "<iframe", "<img", "@import"))
    assert external_reference.search(PAGE) is None
    assert "<script " not in PAGE
    assert "http://" not in script and "https://" not in script

    sample_page = '<script src="https://cdn.example/x.js"></script>'
    assert external_reference.search(sample_page) is not None


def test_watch_page_is_one_document_with_one_inline_script_and_style_block():
    from acezero.ui.watch_page import PAGE

    assert isinstance(PAGE, str)
    assert PAGE.startswith("<!doctype html>")
    assert PAGE.count("<script>") == 1
    assert PAGE.count("</script>") == 1
    assert PAGE.count("<style>") == 1
    assert PAGE.count("</style>") == 1
