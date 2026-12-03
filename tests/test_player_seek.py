"""Player timeline: pause, seek back/forward across chunks, end callbacks once."""

import threading
import time

import numpy as np

from kyenote.audio import Player


class FakeStream:
    """Consumes audio at 40x real time so tests stay quick."""

    def __init__(self, rate, log):
        self.rate = rate
        self.log = log

    def write(self, block):
        self.log.append(len(block))
        time.sleep(len(block) / self.rate / 40)

    def stop(self):
        pass

    def close(self):
        pass


def make_player():
    written = []
    p = Player(open_stream=lambda rate: FakeStream(rate, written))
    events = []
    p.on_chunk_start = lambda tag: events.append(("start", tag))
    p.on_chunk_end = lambda tag: events.append(("end", tag))
    idle = threading.Event()
    p.on_idle = idle.set
    return p, events, idle, written


def pcm(seconds, rate=8000):
    return np.zeros(int(seconds * rate), dtype="<i2").tobytes()


def wait(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.005)
    return False


def test_plays_all_chunks_in_order_and_goes_idle():
    p, events, idle, _ = make_player()
    p.start()
    for i in range(3):
        p.enqueue(i, pcm(1.0), 8000)
    p.finish_when_empty()
    assert idle.wait(5)
    assert [e for e in events if e[0] == "end"] == [("end", 0), ("end", 1), ("end", 2)]
    assert p.buffered() == 3.0


def test_pause_holds_position():
    p, events, idle, _ = make_player()
    p.start()
    p.enqueue("a", pcm(4.0), 8000)
    assert wait(lambda: p.elapsed() > 0.5)
    p.pause()
    time.sleep(0.05)
    at = p.elapsed()
    time.sleep(0.15)
    assert abs(p.elapsed() - at) < 0.06
    p.resume()
    assert wait(lambda: p.elapsed() > at + 0.3)
    p.stop()


def test_seek_back_and_forward_across_chunks():
    p, events, idle, _ = make_player()
    p.start()
    for i in range(4):
        p.enqueue(i, pcm(5.0), 8000)
    assert wait(lambda: p.elapsed() > 6.0)  # inside chunk 1
    p.pause()
    time.sleep(0.03)
    before = p.elapsed()
    p.seek(-10)
    assert wait(lambda: p.elapsed() < 0.5)
    assert p.current()[0] == 0
    p.seek(+12)
    assert wait(lambda: p.current()[0] in (1, 2) and p.elapsed() > before)
    p.seek(+100)  # clamps to what has arrived
    assert wait(lambda: p.current()[0] == 3)
    p.resume()
    p.finish_when_empty()
    assert idle.wait(5)
    ends = [e[1] for e in events if e[0] == "end"]
    assert sorted(ends) == [0, 1, 2, 3]  # each chunk reported once, even when skipped


def test_seek_back_from_start_clamps_to_zero():
    p, events, idle, _ = make_player()
    p.start()
    p.enqueue("x", pcm(3.0), 8000)
    assert wait(lambda: p.elapsed() > 0.3)
    p.seek(-10)
    assert wait(lambda: p.elapsed() < 0.3)
    p.stop()


def test_stop_ends_without_idle():
    p, events, idle, _ = make_player()
    p.start()
    p.enqueue("x", pcm(3.0), 8000)
    assert wait(lambda: p.elapsed() > 0.2)
    p.stop()
    time.sleep(0.1)
    assert not idle.is_set()
    assert not p.active
