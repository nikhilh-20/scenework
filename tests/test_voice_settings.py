import json

import pytest

from scenework import cli, config, speaker, storage, voice_settings
from scenework.errors import BookError


def run_cli(args, capsys):
    code = cli.main(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.fixture
def player(monkeypatch):
    """An audio player is found."""
    monkeypatch.setattr(speaker, "find_players", lambda: ["/usr/bin/paplay"])


@pytest.fixture
def fake_download_voice(monkeypatch):
    """Replace piper's own download function (imported inside the module's helper)."""
    import piper_tts.download_voices as module
    calls = []

    def fake(voice, download_dir, force_redownload=False):
        calls.append((voice, download_dir))
        (download_dir / (voice + config.VOICE_MODEL_SUFFIX)).write_bytes(b"model")
        (download_dir / (voice + config.VOICE_MODEL_SUFFIX + config.JSON_FILE_SUFFIX)).write_text("{}")

    monkeypatch.setattr(module, "download_voice", fake)
    return calls


# --- reading the setting ---------------------------------------------------------------------------------

def test_a_missing_file_means_off(data_dir):
    assert voice_settings.is_enabled(data_dir) is False


@pytest.mark.parametrize("value", [True, False])
def test_the_setting_round_trips(data_dir, value):
    data_dir.mkdir()
    voice_settings._write_enabled(data_dir, value)
    assert voice_settings.is_enabled(data_dir) is value
    assert json.loads(storage.voice_settings_path(data_dir).read_text()) == {"enabled": value}


@pytest.mark.parametrize("content", [
    "not json", "[]", "{}", '{"enabled": "yes"}', '{"enabled": 1}', '{"enabled": null}',
    '{"enabled": true, "extra": 1}', '{"on": true}', '"true"'])
def test_a_damaged_settings_file_raises(data_dir, content):
    data_dir.mkdir()
    storage.voice_settings_path(data_dir).write_text(content)
    with pytest.raises(BookError, match="damaged"):
        voice_settings.is_enabled(data_dir)


# --- turning on and off ----------------------------------------------------------------------------------

def test_turn_on_downloads_when_the_model_is_missing(data_dir, player, fake_download_voice):
    assert voice_settings.turn_on(data_dir) == {"voice": "on"}
    assert fake_download_voice == [(config.VOICE_NAME, storage.voices_dir(data_dir))]
    assert voice_settings.is_enabled(data_dir) is True


def test_turn_on_does_not_download_when_the_model_exists(data_dir, player, fake_download_voice):
    storage.voices_dir(data_dir).mkdir(parents=True)
    storage.voice_model_path(data_dir).write_bytes(b"model")
    storage.voice_model_config_path(data_dir).write_text("{}")
    voice_settings.turn_on(data_dir)
    assert fake_download_voice == []
    assert voice_settings.is_enabled(data_dir) is True


def test_turn_on_downloads_when_only_the_model_file_exists(data_dir, player, fake_download_voice):
    storage.voices_dir(data_dir).mkdir(parents=True)
    storage.voice_model_path(data_dir).write_bytes(b"model")
    voice_settings.turn_on(data_dir)
    assert fake_download_voice == [(config.VOICE_NAME, storage.voices_dir(data_dir))]


def test_turn_on_downloads_when_only_the_settings_file_exists(data_dir, player, fake_download_voice):
    storage.voices_dir(data_dir).mkdir(parents=True)
    storage.voice_model_config_path(data_dir).write_text("{}")
    voice_settings.turn_on(data_dir)
    assert len(fake_download_voice) == 1


def test_the_settings_file_of_the_model_is_named_after_the_model(data_dir):
    assert storage.voice_model_config_path(data_dir).name == storage.voice_model_path(data_dir).name + ".json"


def test_turn_on_without_a_player_leaves_the_setting_and_downloads_nothing(data_dir, monkeypatch, fake_download_voice):
    monkeypatch.setattr(speaker, "find_players", lambda: [])
    with pytest.raises(BookError, match="No audio player"):
        voice_settings.turn_on(data_dir)
    assert fake_download_voice == []
    assert not storage.voice_settings_path(data_dir).exists()


def test_a_failed_attempt_to_turn_on_does_not_turn_off_a_voice_that_is_on(data_dir, monkeypatch):
    data_dir.mkdir()
    voice_settings._write_enabled(data_dir, True)
    monkeypatch.setattr(speaker, "find_players", lambda: [])
    with pytest.raises(BookError):
        voice_settings.turn_on(data_dir)
    assert voice_settings.is_enabled(data_dir) is True


def test_a_failed_download_is_a_plain_error_and_leaves_the_setting(data_dir, player, monkeypatch):
    import piper_tts.download_voices as module

    def broken(voice, download_dir, force_redownload=False):
        raise OSError("secret network detail")

    monkeypatch.setattr(module, "download_voice", broken)
    with pytest.raises(BookError) as error:
        voice_settings.turn_on(data_dir)
    assert "secret network detail" not in str(error.value)
    assert str(error.value) == config.VOICE_DOWNLOAD_FAILED_MESSAGE
    assert not storage.voice_settings_path(data_dir).exists()


def test_a_download_that_leaves_only_the_model_file_is_an_error(data_dir, player, monkeypatch):
    import piper_tts.download_voices as module

    def partial(voice, download_dir, force_redownload=False):
        (download_dir / (voice + config.VOICE_MODEL_SUFFIX)).write_bytes(b"model")

    monkeypatch.setattr(module, "download_voice", partial)
    with pytest.raises(BookError, match="could not be downloaded"):
        voice_settings.turn_on(data_dir)
    assert not storage.voice_settings_path(data_dir).exists()


def test_a_download_that_leaves_no_model_file_is_an_error(data_dir, player, monkeypatch):
    import piper_tts.download_voices as module
    monkeypatch.setattr(module, "download_voice", lambda voice, download_dir, force_redownload=False: None)
    with pytest.raises(BookError, match="could not be downloaded"):
        voice_settings.turn_on(data_dir)
    assert not storage.voice_settings_path(data_dir).exists()


def test_turn_off_writes_false_even_with_no_file(data_dir):
    data_dir.mkdir()
    assert voice_settings.turn_off(data_dir) == {"voice": "off"}
    assert voice_settings.is_enabled(data_dir) is False


def test_status_reports_on_and_off(data_dir):
    data_dir.mkdir()
    assert voice_settings.status(data_dir) == {"voice": "off"}
    voice_settings._write_enabled(data_dir, True)
    assert voice_settings.status(data_dir) == {"voice": "on"}


# --- the command line ------------------------------------------------------------------------------------

def test_the_cli_turns_the_voice_on_and_off(data_dir, player, fake_download_voice, capsys):
    code, out, err = run_cli(["voice", "on", "--data-dir", str(data_dir)], capsys)
    assert (code, json.loads(out), err) == (0, {"voice": "on"}, "")
    assert run_cli(["voice", "status", "--data-dir", str(data_dir)], capsys)[1:] == ('{"voice": "on"}\n', "")
    assert run_cli(["voice", "off", "--data-dir", str(data_dir)], capsys)[1] == '{"voice": "off"}\n'
    assert voice_settings.is_enabled(data_dir) is False


def test_the_cli_without_a_player_exits_one_with_a_plain_message(data_dir, monkeypatch, capsys):
    monkeypatch.setattr(speaker, "find_players", lambda: [])
    code, out, err = run_cli(["voice", "on", "--data-dir", str(data_dir)], capsys)
    assert code == 1 and out == ""
    assert "No audio player" in err and "Could not turn on the voice" in err and "Traceback" not in err


def test_the_cli_with_a_damaged_settings_file_exits_one(data_dir, capsys):
    data_dir.mkdir()
    storage.voice_settings_path(data_dir).write_text("oops")
    code, out, err = run_cli(["voice", "status", "--data-dir", str(data_dir)], capsys)
    assert code == 1 and out == "" and "Traceback" not in err


def test_voice_with_no_action_shows_the_status_from_the_default_data_folder(data_dir, monkeypatch, capsys):
    monkeypatch.setattr(config, "DEFAULT_DATA_DIR", data_dir)
    data_dir.mkdir()
    voice_settings._write_enabled(data_dir, True)
    code, out, err = run_cli(["voice"], capsys)
    assert (code, json.loads(out), err) == (0, {"voice": "on"}, "")


def test_an_unknown_voice_action_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["voice", "loud"])
    assert exit_info.value.code == 2


def test_voice_commands_are_not_allowed_during_a_scene():
    assert ("voice", "on") not in config.ALLOWED_SCENE_SUBCOMMANDS
    assert ("voice", "status") not in config.ALLOWED_SCENE_SUBCOMMANDS
