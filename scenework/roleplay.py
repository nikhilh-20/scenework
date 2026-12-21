"""What the hooks do during a scene: count the user's turns, record both sides, and end the scene.

on_prompt runs when the user sends a message. It adds the brief, the turn
number and the rules to the message, so the partner does not have to remember
them. on_stop runs when the model finishes a reply. It records the partner's
line and ends the scene when the partner writes an end marker. The user can
also end it with the stop word. There is no limit on the number of turns.
Each returns the hook's answer as a dict, or None for no answer. The text
given to the model is in the template files (config.TEMPLATES_DIR), not here.
"""
import json
import logging
import re

from scenework import config, scene_state, scenes, storage, templates, transcript

logger = logging.getLogger(__name__)

_END_MARKER = re.compile(config.END_MARKER_PATTERN)


def _context_answer(context):
    """The UserPromptSubmit answer that adds text to the user's message."""
    return {"hookSpecificOutput": {"hookEventName": config.PROMPT_HOOK_EVENT, "additionalContext": context}}


def _block_answer(reason):
    """The Stop answer that makes the model go on, with the reason as its next instruction."""
    return {"decision": "block", "reason": reason}


def _scene_over_text(active, templates_dir):
    """The text that tells the model the scene is over and what to do next."""
    return templates.render(config.SCENE_OVER_TEMPLATE,
                            {"end_reason": active["end_reason"], "scene_id": active["scene_id"]}, templates_dir)


def _partner_text(data_dir, active, turn, templates_dir):
    """The text for the partner's reply: the brief without profile_basis, the turn number and the rules."""
    brief = storage.read_json(storage.scene_brief_path(data_dir, active["slug"], active["scene_id"]))
    return templates.render(config.PARTNER_TURN_TEMPLATE, {
        "brief_json": json.dumps(scenes.public_brief(brief), ensure_ascii=False, separators=(",", ":")),
        "turn": turn}, templates_dir)


def _end_and_answer(data_dir, active, end_reason, template, templates_dir):
    """End the scene and return the context that tells the model what to do next."""
    scenes.end_scene(data_dir, active, end_reason)
    return _context_answer(templates.render(template, {"end_reason": end_reason, "scene_id": active["scene_id"]},
                                            templates_dir))


def _playing_answer(data_dir, active, prompt, templates_dir):
    """The answer to a message in a scene that is being played.

    The stop word ends the scene ("user-stop") and is not recorded. Otherwise
    the turn count goes up by one (there is no upper limit), the message is
    recorded word for word, and the brief, turn number and rules are added.
    """
    if prompt.strip().lower() == config.STOP_WORD:
        return _end_and_answer(data_dir, active, config.END_REASON_USER_STOP,
                               config.USER_STOPPED_TEMPLATE, templates_dir)
    turn = active["turn"] + 1
    transcript.append_line(data_dir, active["slug"], active["scene_id"], config.SPEAKER_USER, turn, prompt)
    scenes.advance_turn(data_dir, active)
    return _context_answer(_partner_text(data_dir, active, turn, templates_dir))


def on_prompt(hook_input, data_dir, templates_dir=config.TEMPLATES_DIR):
    """The answer to a message the user sent, or None when the message is not part of a scene.

    - No active scene, a scene that another session owns, or a message that starts with "/":
      nothing is added or recorded.
    - The scene has ended: the model is told to run the finish steps.
    - Otherwise the message is a line of the roleplay (see _playing_answer).
    """
    active = scene_state.read_active_for(data_dir, hook_input)
    if active is None:
        return None
    prompt = hook_input.get("prompt")
    if not isinstance(prompt, str):
        raise ValueError("the hook input has no prompt text")
    if prompt.startswith(config.SLASH_PREFIX):
        logger.debug("slash message during scene %s ignored", active["scene_id"])
        return None
    if active["status"] == config.SCENE_ENDED:
        return _context_answer(_scene_over_text(active, templates_dir))
    if active["status"] != config.SCENE_PLAYING:
        raise ValueError(f"the active scene has the status {active['status']!r}")
    return _playing_answer(data_dir, active, prompt, templates_dir)


def split_end_marker(text):
    """Split a reply into (its text without marker lines, the end reason of the first marker or None).

    A marker is a line that is only "[SCENE OVER: deal]" or "[SCENE OVER: walk-away]"
    (spaces around it are ignored). The same words inside a sentence are not a marker.
    """
    kept, reason = [], None
    for line in text.splitlines():
        found = _END_MARKER.match(line.strip())
        if found is None:
            kept.append(line)
        elif reason is None:
            reason = found.group(1)
    return "\n".join(kept).strip(), reason


def _answers_a_user_line(data_dir, active):
    """True if the last transcript line is a user line, so the reply that just ended answers it.

    A reply to a slash message (which the prompt hook does not record) comes
    after a partner line or the opening line, and is not a line of the roleplay.
    """
    last = transcript.last_line(data_dir, active["slug"], active["scene_id"])
    return last is not None and last["speaker"] == config.SPEAKER_USER


def on_stop(hook_input, data_dir, templates_dir=config.TEMPLATES_DIR):
    """Record the partner's reply and end the scene if it is over. Returns the answer, or None.

    Nothing happens when there is no scene (or another session owns it), the scene is not "playing", or the
    hook is running because an earlier answer of this hook made the model go on
    (stop_hook_active). At turn 0 nothing is recorded: the opening line is
    written to the transcript by "scene start", and the model's message at
    turn 0 also holds text for the user. Later, a reply is recorded only when
    it answers a user line (see _answers_a_user_line), without its end marker
    lines. An answer is returned only when the scene ends here: it makes the
    model go on with the finish steps.
    """
    active = scene_state.read_active_for(data_dir, hook_input)
    if active is None or active["status"] != config.SCENE_PLAYING or hook_input.get("stop_hook_active"):
        return None
    if active["turn"] == 0:
        logger.debug("scene %s: turn 0, the opening line is already in the transcript", active["scene_id"])
        return None
    message = hook_input.get("last_assistant_message")
    if not isinstance(message, str):
        logger.debug("scene %s: the reply has no text; nothing recorded", active["scene_id"])
        return None
    if not _answers_a_user_line(data_dir, active):
        logger.debug("scene %s: the reply does not answer a user line; nothing recorded", active["scene_id"])
        return None
    text, marker_reason = split_end_marker(message)
    if text:
        transcript.append_line(data_dir, active["slug"], active["scene_id"], config.SPEAKER_PARTNER,
                               active["turn"], text)
    if marker_reason is None:
        return None
    scenes.end_scene(data_dir, active, marker_reason)
    return _block_answer(_scene_over_text({**active, "end_reason": marker_reason}, templates_dir))
