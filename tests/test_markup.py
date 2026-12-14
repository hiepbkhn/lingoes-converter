from __future__ import annotations

from ld2conv.markup import html_from_markup, ldf_to_html, ldf_to_text


def test_simple_entry() -> None:
    fragment = "<C><F><H /><I><N>アーバン, urban</N></I></F></C>"
    assert ldf_to_text(fragment) == "アーバン, urban"


def test_multi_sense_entry() -> None:
    fragment = (
        "<C><F><H /><I><N>調書 [ちょうしょ], protocol, preliminary memo</N></I></F>\n"
        "   <F><H /><I><N>:01\t長所 [ちょうしょ], strong point</N></I></F></C>"
    )
    assert ldf_to_text(fragment) == (
        "調書 [ちょうしょ], protocol, preliminary memo\n"
        ":01 長所 [ちょうしょ], strong point"
    )


def test_cdata_is_used_verbatim() -> None:
    fragment = "<C><![CDATA[<b>raw</b> & text]]></C>"
    assert ldf_to_text(fragment) == "<b>raw</b> & text"


def test_cdata_multiline() -> None:
    fragment = "<![CDATA[line one\nline two]]>"
    assert ldf_to_text(fragment) == "line one\nline two"


def test_phonetic_block() -> None:
    assert ldf_to_text("<H><L>abc</L></H>def") == "[abc] def"
    assert ldf_to_text("<H />only") == "only"


def test_empty_phonetic_block() -> None:
    assert ldf_to_text("<H>  </H>text") == "text"


def test_breaks_and_containers() -> None:
    fragment = "<C><F><N>one</N></F><F><N>two</N></F></C>"
    assert ldf_to_text(fragment) == "one\ntwo"
    assert ldf_to_text("a<br/>b<br>c<n/>d") == "a\nb\nc\nd"


def test_entities() -> None:
    assert ldf_to_text("a &amp; b &lt;c&gt;") == "a & b <c>"


def test_reference_tags() -> None:
    assert ldf_to_text("<ref>word</ref>") == "word"
    assert ldf_to_text('<Y O="target">label</Y>') == "label"


def test_unknown_tags_are_transparent() -> None:
    assert ldf_to_text("<foo>bar</foo>") == "bar"
    assert ldf_to_text("<U><M>coloured</M></U>") == "coloured"


def test_images_are_removed() -> None:
    assert ldf_to_text('<C>before<img src="x.png" />after</C>') == "beforeafter"


def test_control_characters_and_whitespace() -> None:
    assert ldf_to_text("a\x00b  c\td") == "ab c d"
    assert ldf_to_text("  one  \n\n  two  ") == "one\ntwo"
    assert ldf_to_text("a&nbsp;b") == "a b"


def test_text_from_markup_accepts_bytes() -> None:
    assert ldf_to_text("<C>辞書</C>".encode("utf-8")) == "辞書"
    assert ldf_to_text("<C>辞書</C>".encode("euc-jp"), "euc-jp") == "辞書"


def test_html_basic_tags() -> None:
    assert html_from_markup("<b>bold</b> <i>it</i>") == "<b>bold</b> <i>it</i>"
    assert html_from_markup("<br/>") == "<br>"
    assert html_from_markup("5 &lt; 6 &amp; 7") == "5 &lt; 6 &amp; 7"


def test_html_whitelists_attributes() -> None:
    result = html_from_markup(
        '<font color="#c00000" onclick="evil()">red</font>'
        '<a href="javascript:evil()">x</a>'
    )
    assert result == '<font color="#c00000">red</font><a>x</a>'


def test_html_drops_scripts_and_unknown_tags() -> None:
    assert html_from_markup("<script>alert(1)</script>text") == "text"
    assert html_from_markup("<foo>bar</foo>") == "bar"


def test_html_references() -> None:
    assert (
        html_from_markup("<ref>word</ref>")
        == '<a href="bword://word">word</a>'
    )
    assert (
        html_from_markup('<Y O="target">label</Y>')
        == '<a href="bword://target">label</a>'
    )


def test_html_cdata() -> None:
    assert html_from_markup("<![CDATA[one\ntwo < three]]>") == (
        "one<br>two &lt; three"
    )


def test_html_phonetic() -> None:
    assert html_from_markup("<H><L>abc</L></H>def") == (
        '<span class="phonetic">[abc]</span> def'
    )


def test_html_escapes_text() -> None:
    assert html_from_markup("<N>a & b</N>") == "a &amp; b"


def test_ldf_to_html_bytes() -> None:
    assert ldf_to_html("<C>辞書</C>".encode("utf-8")) == "辞書"
