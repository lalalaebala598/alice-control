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


def test_extracts_text_from_full_glagol_event_payload():
    event = {
        "status": "SUCCESS",
        "payload": {
            "response": {
                "payload": {
                    "voiceResponse": {
                        "outputSpeech": {"text": "Я нашла подходящий плейлист."}
                    }
                }
            }
        },
    }
    assert _extract_response_text(event) == "Я нашла подходящий плейлист."


def test_extracts_tts_text_and_joins_speech_parts():
    event = {"vins_response": {"tts_text": ["Первая фраза.", "Вторая фраза."]}}
    assert _extract_response_text(event) == "Первая фраза. Вторая фраза."


def test_ignores_unrelated_message_metadata():
    event = {"status": "SUCCESS", "requestId": "123", "device": {"name": "Станция"}}
    assert _extract_response_text(event) is None


def test_response_parser_stops_at_reasonable_depth():
    event = {"payload": {"payload": {"payload": {"payload": {"text": "Глубокий ответ."}}}}}
    assert _extract_response_text(event) == "Глубокий ответ."



def test_response_diagnostic_reports_paths_without_text_contents():
    from alice_control.glagol import _response_text_field_paths

    event = {
        "status": "SUCCESS",
        "payload": {"speech": {"outputSpeech": {"text": "Секретный текст ответа"}}},
    }
    paths = _response_text_field_paths(event)
    assert "payload.speech" in paths
    assert "payload.speech.outputSpeech" in paths
    assert "payload.speech.outputSpeech.text" in paths
    assert "Секретный текст ответа" not in " ".join(paths)
