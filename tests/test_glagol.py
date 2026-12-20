from alice_control.glagol import _extract_response_text


def test_extracts_legacy_vins_text():
    assert _extract_response_text({"text": "Привет"}) == "Привет"


def test_extracts_nested_response_text():
    payload = {"payload": {"response": {"text": "На улице дождь."}}}
    assert _extract_response_text(payload) == "На улице дождь."


def test_extracts_output_speech_text_from_newer_firmware():
    payload = {"payload": {"response": {"output_speech": {"text": "Добрый вечер."}}}}
    assert _extract_response_text(payload) == "Добрый вечер."


def test_ignores_empty_or_non_text_payloads():
    assert _extract_response_text({"status": "SUCCESS"}) is None
    assert _extract_response_text({"text": "  "}) is None


def test_extracts_text_from_list_of_speech_parts():
    payload = {"output_speech": [{"text": "Первая часть."}, {"text": "Вторая часть."}]}
    assert _extract_response_text(payload) == "Первая часть."
