import numpy as np
import pytest

from core import (Controller, Settings, insert_text, key_label, load_settings, save_settings, split_at_pauses,
                  status_text)


# --- Controller -----------------------------------------------------------
def test_push_hold_starts_then_stops():
    c = Controller("ctrl_r", "push")
    assert c.on_key("ctrl_r", True, 0.0) == "start"
    assert c.on_key("ctrl_r", False, 1.0) == "stop"
    assert not c.recording


def test_push_auto_repeat_ignored():
    c = Controller("ctrl_r", "push")
    assert [c.on_key("ctrl_r", True, t) for t in (0.0, 0.1, 0.2)] == ["start", None, None]
    assert c.on_key("ctrl_r", False, 1.0) == "stop"


@pytest.mark.parametrize("mode", ["push", "toggle"])
def test_short_tap_cancels(mode):
    c = Controller("ctrl_r", mode)
    assert c.on_key("ctrl_r", True, 0.0) == "start"
    if mode == "push":
        assert c.on_key("ctrl_r", False, 0.1) == "cancel"
    else:
        assert c.on_key("ctrl_r", False, 0.05) is None
        assert c.on_key("ctrl_r", True, 0.1) == "cancel"
    assert not c.recording


def test_toggle_press_start_press_stop_release_ignored():
    c = Controller("f9", "toggle")
    assert c.on_key("f9", True, 0.0) == "start"
    assert c.on_key("f9", False, 0.05) is None
    assert c.on_key("f9", True, 2.0) == "stop"
    assert c.on_key("f9", False, 2.05) is None


def test_toggle_auto_repeat_ignored():
    c = Controller("f9", "toggle")
    assert [c.on_key("f9", True, t) for t in (0.0, 0.5, 0.6, 0.7)] == ["start", None, None, None]
    assert c.on_key("f9", False, 0.8) is None
    assert c.on_key("f9", True, 2.0) == "stop"


def test_other_keys_ignored():
    c = Controller("ctrl_r", "push")
    assert c.on_key("a", True, 0.0) is None
    assert c.on_key("ctrl_l", True, 0.0) is None
    assert not c.recording


def test_set_mode_while_recording_cancels_and_applies():
    c = Controller("ctrl_r", "push")
    c.on_key("ctrl_r", True, 0.0)
    assert c.set_mode("toggle") == "cancel"
    assert c.mode == "toggle" and not c.recording
    assert c.set_mode("push") is None


def test_set_key_while_recording_cancels_old_key_dead_new_key_live():
    c = Controller("ctrl_r", "push")
    c.on_key("ctrl_r", True, 0.0)
    assert c.set_key("f9") == "cancel"
    assert c.on_key("ctrl_r", True, 1.0) is None
    assert c.on_key("f9", True, 1.0) == "start"


def test_unknown_mode_rejected():
    with pytest.raises(ValueError):
        Controller("ctrl_r", "hold")
    with pytest.raises(ValueError):
        Controller("ctrl_r", "push").set_mode("hold")


# --- settings -------------------------------------------------------------
def test_settings_missing_file_gives_defaults(tmp_path):
    assert load_settings(tmp_path / "nope.json") == Settings()


@pytest.mark.parametrize("body", ["not json{", "", "[]", '"str"', '{"key": 5, "mode": ["x"]}'])
def test_settings_garbage_gives_defaults(tmp_path, body):
    p = tmp_path / "s.json"
    p.write_text(body)
    assert load_settings(p) == Settings()


def test_settings_unknown_mode_falls_back_but_keeps_key(tmp_path):
    p = tmp_path / "s.json"
    p.write_text('{"key": "f9", "mode": "hold"}')
    assert load_settings(p) == Settings(key="f9", mode="push")


def test_settings_round_trip_creates_folder(tmp_path):
    p = tmp_path / "sub" / "s.json"
    save_settings(p, Settings(key="f8", mode="toggle"))
    assert load_settings(p) == Settings(key="f8", mode="toggle")


# --- split_at_pauses (sr=1000 keeps arrays small; 30 s = 30000 samples) ----
def test_short_clip_not_split():
    x = np.ones(10_000, np.float32)
    out = split_at_pauses(x, sr=1000)
    assert len(out) == 1 and out[0] is x


def test_long_clip_cut_in_the_pause_nothing_lost():
    x = np.random.default_rng(0).normal(0, 0.3, 70_000).astype(np.float32)
    x[27_000:27_300] = 0  # the pause, inside the last 5 s before the 30 s point
    out = split_at_pauses(x, sr=1000)
    assert 27_000 <= len(out[0]) <= 27_300
    assert all(len(p) <= 30_000 for p in out)
    assert np.array_equal(np.concatenate(out), x)


# --- insert_text ----------------------------------------------------------
class FakeClip:
    def __init__(self, content, text=True, paste_fails=False):
        self.content, self.text, self.paste_fails, self.log = content, text, paste_fails, []

    def has_text(self):
        return self.text

    def get(self):
        return self.content

    def set(self, s):
        self.content = s

    def paste(self):
        self.log.append(("paste", self.content))
        if self.paste_fails:
            raise RuntimeError("no focus")

    def type_text(self, s):
        self.log.append(("type", s))


def test_insert_pastes_and_restores_text_clipboard():
    clip = FakeClip("old")
    insert_text("hello", clip, wait=0)
    assert clip.log == [("paste", "hello")] and clip.content == "old"


def test_insert_restores_even_if_paste_fails():
    clip = FakeClip("old", paste_fails=True)
    with pytest.raises(RuntimeError):
        insert_text("hello", clip, wait=0)
    assert clip.content == "old"


def test_insert_types_when_clipboard_is_not_text():
    clip = FakeClip("IMAGE", text=False)
    insert_text("hello", clip, wait=0)
    assert clip.log == [("type", "hello")] and clip.content == "IMAGE"


@pytest.mark.parametrize("silence", ["", "   ", "\n"])
def test_insert_ignores_empty_transcript(silence):
    clip = FakeClip("old")
    insert_text(silence, clip, wait=0)
    assert clip.log == [] and clip.content == "old"


# --- key_label / status_text ----------------------------------------------
@pytest.mark.parametrize("name,label", [
    ("ctrl_r", "Right Ctrl"), ("alt_l", "Left Alt"), ("alt_gr", "AltGr"), ("f13", "F13"),
    ("scroll_lock", "Scroll Lock"), ("a", "A"), ("vk226", "Key 226"), ("esc", "Esc"),
])
def test_key_label(name, label):
    assert key_label(name) == label


def test_status_text_states_and_modes():
    assert status_text("ready", "ctrl_r", "push") == "Ready. Hold Right Ctrl to talk."
    assert status_text("ready", "f9", "toggle") == "Ready. Tap F9 to start."
    assert status_text("rec", "f9", "push") == "Listening..."
    assert status_text("rec", "f9", "toggle") == "Listening... tap F9 to stop."
    assert status_text("busy", "f9", "push") == "Transcribing..."
    assert status_text("loading", "f9", "push") == "Loading speech model..."


def test_status_text_error_shows_detail_and_long_text_is_cut():
    assert status_text("error", "f9", "push", "No microphone found.") == "No microphone found."
    assert "log.txt" in status_text("error", "f9", "push")
    long = status_text("error", "f9", "push", "x" * 300)
    assert len(long) == 80 and long.endswith("...")


def test_make_combo_orders_modifiers_and_merges_sides():
    from core import make_combo
    assert make_combo(["space", "ctrl_l"]) == "ctrl+space"
    assert make_combo(["shift_r", "ctrl_r", "cmd"]) == "ctrl+shift+cmd"
    assert make_combo(["ctrl_r"]) == "ctrl_r"  # one key keeps its side
    assert make_combo(["f9", "f9"]) == "f9"


def test_combo_push_needs_all_keys_and_stops_on_first_release():
    c = Controller("ctrl+space", "push")
    assert c.on_key("space", True, 0) is None  # only one of two
    assert c.on_key("ctrl_l", True, 0.1) == "start"  # left Ctrl counts as ctrl
    assert c.on_key("space", True, 0.2) is None  # auto-repeat
    assert c.on_key("ctrl_l", False, 1.0) == "stop"
    assert c.on_key("space", False, 1.1) is None


def test_combo_ignores_other_keys_and_short_hold_cancels():
    c = Controller("ctrl+shift", "push")
    assert c.on_key("a", True, 0) is None
    assert c.on_key("ctrl_r", True, 0) is None
    assert c.on_key("shift", True, 0.05) == "start"
    assert c.on_key("shift", False, 0.1) == "cancel"  # under 0.3 s


def test_combo_toggle_flips_each_time_combo_goes_down():
    c = Controller("ctrl+space", "toggle")
    assert [c.on_key("ctrl_l", True, 0), c.on_key("space", True, 0)] == [None, "start"]
    assert c.on_key("space", True, 0.1) is None  # auto-repeat
    c.on_key("space", False, 0.2); c.on_key("ctrl_l", False, 0.2)
    assert [c.on_key("ctrl_l", True, 5), c.on_key("space", True, 5)] == [None, "stop"]


def test_combo_label_and_status():
    assert key_label("ctrl+space") == "Ctrl + Space"
    assert key_label("ctrl+cmd") == "Ctrl + Win"
    assert key_label("f9") == "F9"
    assert "Ctrl + Space" in status_text("ready", "ctrl+space", "push")


def test_plus_key_alone_and_in_combo():
    c = Controller("+", "push")  # a lone "+" is a key, not a separator
    assert c.on_key("+", True, 0) == "start"
    c = Controller("ctrl+plus", "push")  # the capture names the plus key "plus"
    assert c.on_key("ctrl_l", True, 0) is None
    assert c.on_key("plus", True, 0) == "start"


def test_abort_clears_held_keys():
    c = Controller("ctrl+space", "push")
    c.on_key("ctrl_l", True, 0)
    c.abort()  # the key-up never reaches us while capturing
    assert c.on_key("ctrl_l", True, 1) is None and c.on_key("space", True, 1) == "start"


def test_dot_layout_scrolls_left_and_louder_is_bigger():
    from core import dot_layout
    a = dot_layout([0.0, 0.0, 1.0], 0, 8, 16, 1.5, 3.6)
    assert a[0][1] == 0 and a[1][1] == 1.5 and abs(a[2][1] - 3.6) < 1e-9  # left end shrinks away
    b = dot_layout([0.0, 0.0, 1.0], 4, 8, 16, 1.5, 3.6)
    assert b[2][0] == a[2][0] - 4  # moved left
