"""The voice setting: whether the partner's lines are read aloud, and what turning it on needs.

The setting is one file, <data folder>/voice.json, holding {"enabled": true or false}.
A missing file means the voice is off. A file with any other content is an
error and is not guessed at. Turning the voice on makes sure the voice model
is downloaded and an audio player exists first, so a voice that is "on" can play.
"""
import logging

from scenework import config, speaker, storage
from scenework.errors import BookError

logger = logging.getLogger(__name__)


def _damaged(path):
    """The error for a settings file that does not have the expected content."""
    logger.debug("voice settings file has unexpected content: %s", path)
    return BookError(f"A saved file is damaged: {path}.")


def is_enabled(data_dir):
    """True if the voice is on. A missing file is off; a file of any other shape is a BookError."""
    path = storage.voice_settings_path(data_dir)
    if not path.is_file():
        return False
    data = storage.read_json(path)
    if not isinstance(data, dict) or set(data) != set(config.VOICE_SETTINGS_KEYS):
        raise _damaged(path)
    if not isinstance(data["enabled"], bool):
        raise _damaged(path)
    return data["enabled"]


def _write_enabled(data_dir, enabled):
    """Save the setting."""
    storage.write_json_atomic(storage.voice_settings_path(data_dir), {"enabled": enabled})
    logger.debug("voice setting saved: enabled=%s", enabled)


def _download_voice(data_dir):
    """Download the voice model and its settings file into the voices folder.

    The download library is imported here so that the hooks and the other
    commands do not load it.
    """
    from piper_tts.download_voices import download_voice
    folder = storage.voices_dir(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    logger.debug("downloading the voice %s into %s", config.VOICE_NAME, folder)
    download_voice(config.VOICE_NAME, folder)


def _model_files_exist(data_dir):
    """True if both the voice model and its settings file are in the voices folder."""
    return storage.voice_model_path(data_dir).is_file() and storage.voice_model_config_path(data_dir).is_file()


def _ensure_voice_model(data_dir):
    """Download the voice if the model file or its settings file is missing. A failed download is a BookError."""
    if _model_files_exist(data_dir):
        logger.debug("the voice model is already in place")
        return
    try:
        _download_voice(data_dir)
    except Exception as error:
        logger.exception("the voice download failed")
        raise BookError(config.VOICE_DOWNLOAD_FAILED_MESSAGE) from error
    if not _model_files_exist(data_dir):
        logger.debug("the download finished but a voice file is missing in %s", storage.voices_dir(data_dir))
        raise BookError(config.VOICE_DOWNLOAD_FAILED_MESSAGE)


def _state_name(enabled):
    """The word shown to the user for the setting."""
    return config.VOICE_STATE_ON if enabled else config.VOICE_STATE_OFF


def turn_on(data_dir):
    """Turn the voice on. Without an audio player or with a failed download the setting is left as it was.

    The player is checked first so that a machine that cannot play sound does
    not download a large file for nothing.
    """
    if not speaker.find_players():
        raise BookError(config.VOICE_NO_PLAYER_MESSAGE)
    _ensure_voice_model(data_dir)
    _write_enabled(data_dir, True)
    return {"voice": _state_name(True)}


def turn_off(data_dir):
    """Turn the voice off."""
    _write_enabled(data_dir, False)
    return {"voice": _state_name(False)}


def status(data_dir):
    """The current setting as {"voice": "on" or "off"}."""
    return {"voice": _state_name(is_enabled(data_dir))}
