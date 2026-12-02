"""System-audio capture (WASAPI loopback, no microphone) and music analysis.

Audio is analysed in memory and discarded. Nothing is recorded, saved or sent, except when you press
the Mark key: then the last 10 seconds are saved to the marks folder next to Ripple, for tuning.

Pitch method: a constant-Q transform (one filter per semitone) whose windows all end
at the newest sample, so high notes react fast and low notes stay sharp. Overtones are
then subtracted and only clear peaks are kept, which allows chords.
"""
import collections
import ctypes
import math
import threading
import time
from ctypes import POINTER, byref, c_uint32, c_uint64

import numpy as np

LOW_NOTE, N_NOTES = 36, 60            # C2..B6 are shown
N_BINS = 72                           # extra high bins, used for overtones only
Q = 24.0
MAX_WINDOW = 0.25                     # seconds; caps latency of the lowest notes
HARMONICS = ((12, .70), (19, .55), (24, .45), (28, .35), (31, .28), (34, .22), (36, .2))
MAX_NOTES = 8
LEAD_CONFIRM = 0.045                  # seconds a note must last before it counts as a lead note
LEAD_FLOOR = 0.06                     # how loud (vs. the song) a lead note must be
LEAD_HOLD = 0.10                      # seconds a lead note may drop out before it is let go
# detect(local=True): each note is judged against the loudest notes within REGISTER semitones of it, not the
# loudest note anywhere, so a softer right-hand melody isn't lost under loud left-hand chords. LOCAL_MIN keeps
# the cutoff at least this fraction of the overall loudest note, so faint noise doesn't count as notes.
REGISTER = 12
REG_TIME = 1.0                        # seconds the per-register loudest note takes to fade
LOCAL_MIN = 0.15


def note_freq(n):
    return 440.0 * 2 ** ((n - 69) / 12)


class Analyzer:
    """Feed it the newest samples; it gives loudness, bass and per-note strength (0..1)."""

    def __init__(self, rate, q=Q):
        self.rate = rate
        self.size = int(rate * MAX_WINDOW)
        self.kernel = np.zeros((N_BINS, self.size), np.complex64)
        for i in range(N_BINS):
            f = note_freq(LOW_NOTE + i)
            if f > rate * 0.45:
                break
            n = min(self.size, int(rate * q / f))
            w = np.hanning(n)
            self.kernel[i, -n:] = w / w.sum() * 2 * np.exp(-2j * np.pi * f * np.arange(n) / rate)
        t = np.arange(int(rate * 0.12)) / rate
        w = np.hanning(len(t))
        self.bass_kernel = np.array([w / w.sum() * 2 * np.exp(-2j * np.pi * f * t)
                                     for f in (45, 60, 80, 105, 135)], np.complex64)
        self.ref_db, self.note_ref, self.bass_ref = -30.0, 0.02, 0.02
        self.level = self.bass = 0.0
        self.notes = np.zeros(N_NOTES)
        self.mag = None                       # spectrum of this moment, for lead()
        n = np.arange(LOW_NOTE, LOW_NOTE + N_NOTES)
        self.lead_weight = np.exp(-(np.clip(np.abs(n - 72) - 10, 0, None) / 9.0) ** 2)   # melody range
        self.seen = np.zeros(N_NOTES)
        self.gone = np.zeros(N_NOTES)
        self.held = np.zeros(N_NOTES, bool)
        self.reg_ref = np.zeros(N_NOTES)      # loudest note near each note lately (for local=True)

    def _lead_candidates(self):
        """Clear peaks at this moment, minus those that are overtones of a lower one."""
        m, out = self.mag, np.zeros(N_NOTES)
        if m is None:
            return out
        for i in range(N_NOTES):
            if m[i] < 0.0006 or (i and m[i] < m[i - 1]) or m[i] < m[i + 1]:
                continue
            around = np.concatenate([m[max(0, i - 6):max(0, i - 1)], m[i + 2:i + 7]])
            if m[i] < 2.0 * np.median(around):
                continue
            over = max((out[i - step] * gain for step, gain in HARMONICS if i >= step), default=0.0)
            if m[i] > over * 1.15:
                out[i] = m[i] - over * 0.5
        return out

    def lead(self, dt, count=2):
        """Pitch classes (0=C..11=B) of the 1..count most prominent melody notes. Call after detect()."""
        v = self._lead_candidates() * self.lead_weight
        v = np.where(self.held, v * 1.5, v)               # don't hop between near-equal notes
        top = v.max()
        pick = []
        if top > LEAD_FLOOR * self.note_ref:
            for i in np.argsort(-v):
                if len(pick) >= count or v[i] < 0.55 * top:
                    break
                if all((i - j) % 12 for j in pick):       # octave copies are the same key
                    pick.append(int(i))
        chosen = np.zeros(N_NOTES, bool)
        chosen[pick] = True
        self.seen = np.where(chosen, self.seen + dt, 0)
        self.gone = np.where(chosen, 0, self.gone + dt)
        self.held = (self.held & (self.gone < LEAD_HOLD)) | (self.seen >= LEAD_CONFIRM)
        out = np.zeros(12)
        now = [i for i in np.argsort(-v) if self.held[i]][:count]
        for i in now:
            out[(i + LOW_NOTE) % 12] = 1.0
        return out

    def update(self, x, dt, sensitivity=1.0):
        """x: newest self.size samples (float, mono)."""
        dt = min(dt, 0.1)
        rms = float(np.sqrt(np.mean(np.square(x[-int(self.rate * 0.05):])))) if len(x) else 0.0
        db = 20 * math.log10(rms + 1e-9)
        silent = db < -62
        # loudness: the reference follows loud passages quickly and drops slowly, so quiet
        # music still moves the lights and loud music doesn't sit at maximum
        target = max(db, -48.0)
        rate = 2.0 if target > self.ref_db else 0.12
        self.ref_db += (target - self.ref_db) * (1 - math.exp(-dt * rate))
        want = 0.0 if silent else (db + 6 * math.log2(max(sensitivity, .05)) - (self.ref_db - 18)) / 26
        want = min(1.0, max(0.0, want))
        tau = 0.05 if want > self.level else 0.22
        self.level += (want - self.level) * (1 - math.exp(-dt / tau))

        # bass pulse
        nb = self.bass_kernel.shape[1]
        b = 0.0 if silent else float(np.abs(self.bass_kernel @ x[-nb:]).max())
        self.bass_ref = max(b, self.bass_ref * math.exp(-dt / 5), 0.004)
        want = min(1.0, (b / self.bass_ref) ** 1.5 * min(1.0, 0.7 + 0.3 * sensitivity))
        tau = 0.03 if want > self.bass else 0.18
        self.bass += (want - self.bass) * (1 - math.exp(-dt / tau))
        return silent

    def detect(self, x, dt, sensitivity=1.0, silent=False, local=False):
        """Strength 0..1 of each note sounding now. local=True: judged against its own register."""
        self.notes = np.zeros(N_NOTES)
        self.mag = None
        if silent:
            return self.notes
        m = np.abs(self.kernel @ x.astype(np.float32))
        self.mag = m
        self.note_ref = max(float(m.max()), self.note_ref * math.exp(-dt / 4), 0.0012)
        r = m.copy()
        found = []
        if local:
            near = np.lib.stride_tricks.sliding_window_view(np.pad(m[:N_NOTES], REGISTER), 2 * REGISTER + 1)
            self.reg_ref = np.maximum(near.max(axis=1), self.reg_ref * math.exp(-dt / REG_TIME))
            ref = np.maximum(self.reg_ref, self.note_ref * LOCAL_MIN)
        else:
            ref = np.full(N_NOTES, self.note_ref)
        floors = np.maximum(ref * 0.16 / max(sensitivity, .05), 0.0006)
        floor = float(floors.min())
        whole = max(self.note_ref * 0.16 / max(sensitivity, .05), 0.0006)    # the keyboard-wide cutoff
        scale = np.full(N_NOTES, self.note_ref)       # strength is always measured against the whole keyboard:
                                                      # local=True only lets softer notes count at all
        for i in np.argsort(-m[:N_NOTES]):            # strongest first
            if m[i] < floor or len(found) >= MAX_NOTES * 3:
                break
            if m[i] < floors[i]:
                continue
            lo, hi = m[i - 1] if i else 0.0, m[i + 1]
            if m[i] < lo or m[i] < hi:                # must be a local peak
                continue
            around = np.concatenate([m[max(0, i - 6):max(0, i - 1)], m[i + 2:i + 7]])
            if m[i] < 2.2 * np.median(around):        # drums/noise are broad, notes are not
                continue
            found.append(int(i))
        # a peak explained by the overtones of a lower found note is not a new note
        strengths = []
        for i in sorted(found):
            predicted = 0.0
            for j, _s in strengths:
                for step, gain in HARMONICS:
                    if abs(i - j - step) == 0:
                        predicted = max(predicted, m[j] * gain)
            left = r[i] - predicted
            # a peak that could be a lower note's overtone gets no leniency from its own register: in a quiet
            # register an overtone would otherwise look like a strong note of its own
            need = floors[i] if predicted == 0 else max(floors[i], whole)
            if left > need:
                strengths.append((i, left))
        for i, v in sorted(strengths, key=lambda p: -p[1] / scale[p[0]])[:MAX_NOTES]:
            self.notes[i] = min(1.0, 0.35 + 0.65 * (v / scale[i]) ** 0.6)
        return self.notes


class Decimator:
    """Low-pass + downsample to about 11-12 kHz, keeping state between blocks."""

    def __init__(self, rate):
        self.step = max(1, int(rate // 11000))
        self.rate = rate / self.step
        n = 8 * self.step + 1
        k = np.arange(n) - (n - 1) / 2
        h = np.sinc(k * 0.85 / self.step) * np.hamming(n)
        self.h = (h / h.sum()).astype(np.float32)
        self.tail = np.zeros(n - 1, np.float32)

    def __call__(self, block):
        buf = np.concatenate([self.tail, block])
        count = (len(buf) - len(self.h)) // self.step + 1
        if count <= 0:
            self.tail = buf
            return np.zeros(0, np.float32)
        if self.step == 1:
            out = np.convolve(buf, self.h, "valid")[:count]
        else:
            view = np.lib.stride_tricks.sliding_window_view(buf, len(self.h))[::self.step][:count]
            out = view @ self.h
        self.tail = buf[count * self.step:]
        return out.astype(np.float32)


class LoopbackCapture(threading.Thread):
    """Captures whatever the default playback device is playing."""

    HISTORY = 12.0                            # seconds kept for marks (see recent())

    def __init__(self):
        super().__init__(daemon=True)
        self.stop_flag = threading.Event()
        self.lock = threading.Lock()
        self.rate = None
        self.ring = np.zeros(0, np.float32)
        self.history = collections.deque()    # recent blocks, up to HISTORY seconds, kept only in memory
        self.kept = 0
        self.status = "opening audio"

    def recent(self, seconds):
        """The last `seconds` of audio, for a mark. Nothing is kept longer than HISTORY."""
        with self.lock:
            x = np.concatenate(list(self.history)) if self.history else np.zeros(0, np.float32)
        return x[-int(seconds * self.rate):] if self.rate else x

    def latest(self, n):
        with self.lock:
            if len(self.ring) >= n:
                return self.ring[-n:].copy()
            return np.concatenate([np.zeros(n - len(self.ring), np.float32), self.ring])

    def _push(self, x):
        with self.lock:
            self.ring = np.concatenate([self.ring, x])[-int(self.rate):]
            self.history.append(x)
            self.kept += len(x)
            while self.history and self.kept - len(self.history[0]) >= self.HISTORY * self.rate:
                self.kept -= len(self.history.popleft())

    def run(self):
        import comtypes
        comtypes.CoInitialize()
        try:
            while not self.stop_flag.is_set():
                try:
                    self._capture()
                except (comtypes.COMError, OSError, ValueError) as e:
                    self.status = f"audio unavailable, retrying ({e})"
                    self.stop_flag.wait(1.0)
        finally:
            comtypes.CoUninitialize()

    def _capture(self):
        api = _api()
        enum = api.create_enumerator()
        dev = enum.GetDefaultAudioEndpoint(0, 1)
        dev_id = dev.GetId()
        client = dev.Activate(byref(api.IAudioClient._iid_), 23, None).QueryInterface(api.IAudioClient)
        fmt_ptr = client.GetMixFormat()
        fmt = fmt_ptr.contents
        rate, ch, bits = fmt.nSamplesPerSec, fmt.nChannels, fmt.wBitsPerSample
        try:
            client.Initialize(0, 0x20000, 2_000_000, 0, fmt_ptr, None)     # shared, loopback
        finally:
            ctypes.windll.ole32.CoTaskMemFree(ctypes.cast(fmt_ptr, ctypes.c_void_p))
        cap = client.GetService(byref(api.IAudioCaptureClient._iid_)).QueryInterface(api.IAudioCaptureClient)
        dec = Decimator(rate)
        with self.lock:
            self.rate = dec.rate
            self.ring = np.zeros(0, np.float32)
        client.Start()
        self.status = f"listening ({rate} Hz)"
        last_data = checked = time.perf_counter()
        try:
            while not self.stop_flag.is_set():
                got = False
                while cap.GetNextPacketSize():
                    data, frames, flags = cap.GetBuffer(None, None)
                    if flags & 2 or not frames:
                        mono = np.zeros(frames, np.float32)
                    else:
                        raw = ctypes.string_at(data, frames * ch * bits // 8)
                        if bits == 32:
                            x = np.frombuffer(raw, np.float32)
                        elif bits == 16:
                            x = np.frombuffer(raw, np.int16) / np.float32(32768)
                        else:
                            raise ValueError(f"unsupported {bits}-bit audio")
                        mono = x.reshape(-1, ch)[:, :2].mean(axis=1).astype(np.float32)
                    cap.ReleaseBuffer(frames)
                    self._push(dec(mono))
                    got = True
                now = time.perf_counter()
                if got:
                    last_data = now
                elif now - last_data > 0.06:          # nothing is playing: feed silence
                    self._push(np.zeros(int((now - last_data) * self.rate), np.float32))
                    last_data = now
                if now - checked > 2:                 # follow headphone/speaker changes
                    checked = now
                    if enum.GetDefaultAudioEndpoint(0, 1).GetId() != dev_id:
                        return
                self.stop_flag.wait(0.008)
        finally:
            client.Stop()


_cached = None


def _api():
    """COM interface definitions, loaded only when a music mode is first used."""
    global _cached
    if _cached:
        return _cached
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown, CoCreateInstance
    from ctypes.wintypes import BYTE, DWORD, LPWSTR, WORD

    class WAVEFORMATEX(ctypes.Structure):
        _pack_ = 1
        _fields_ = [("wFormatTag", WORD), ("nChannels", WORD), ("nSamplesPerSec", DWORD),
                    ("nAvgBytesPerSec", DWORD), ("nBlockAlign", WORD),
                    ("wBitsPerSample", WORD), ("cbSize", WORD)]

    def m(name, *args):
        return COMMETHOD([], HRESULT, name, *args)

    i, o = ["in"], ["out"]

    class IAudioCaptureClient(IUnknown):
        _iid_ = GUID("{C8ADBD64-E71E-48A0-A4DE-185C395CD317}")
        _methods_ = [m("GetBuffer", (o, POINTER(POINTER(BYTE)), "d"), (o, POINTER(c_uint32), "n"),
                       (o, POINTER(DWORD), "f"), (i, POINTER(c_uint64), "p"), (i, POINTER(c_uint64), "q")),
                     m("ReleaseBuffer", (i, c_uint32, "n")),
                     m("GetNextPacketSize", (o, POINTER(c_uint32), "n"))]

    class IAudioClient(IUnknown):
        _iid_ = GUID("{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}")
        _methods_ = [m("Initialize", (i, DWORD, "share"), (i, DWORD, "flags"), (i, ctypes.c_longlong, "dur"),
                       (i, ctypes.c_longlong, "per"), (i, POINTER(WAVEFORMATEX), "fmt"), (i, POINTER(GUID), "s")),
                     m("GetBufferSize", (o, POINTER(c_uint32), "n")),
                     m("GetStreamLatency", (o, POINTER(ctypes.c_longlong), "l")),
                     m("GetCurrentPadding", (o, POINTER(c_uint32), "n")),
                     m("IsFormatSupported", (i, DWORD, "s"), (i, POINTER(WAVEFORMATEX), "f"),
                       (o, POINTER(POINTER(WAVEFORMATEX)), "c")),
                     m("GetMixFormat", (o, POINTER(POINTER(WAVEFORMATEX)), "f")),
                     m("GetDevicePeriod", (o, POINTER(ctypes.c_longlong), "a"),
                       (o, POINTER(ctypes.c_longlong), "b")),
                     m("Start"), m("Stop"), m("Reset"), m("SetEventHandle", (i, ctypes.c_void_p, "h")),
                     m("GetService", (i, POINTER(GUID), "iid"), (o, POINTER(POINTER(IUnknown)), "p"))]

    class IMMDevice(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [m("Activate", (i, POINTER(GUID), "iid"), (i, DWORD, "ctx"), (i, ctypes.c_void_p, "p"),
                       (o, POINTER(POINTER(IUnknown)), "pp")),
                     m("OpenPropertyStore", (i, DWORD, "a"), (o, POINTER(POINTER(IUnknown)), "p")),
                     m("GetId", (o, POINTER(LPWSTR), "id")),
                     m("GetState", (o, POINTER(DWORD), "s"))]

    class IMMDeviceEnumerator(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [m("EnumAudioEndpoints", (i, DWORD, "f"), (i, DWORD, "s"),
                       (o, POINTER(POINTER(IUnknown)), "p")),
                     m("GetDefaultAudioEndpoint", (i, DWORD, "f"), (i, DWORD, "r"),
                       (o, POINTER(POINTER(IMMDevice)), "p"))]

    class Api:
        pass

    api = Api()
    api.IAudioClient, api.IAudioCaptureClient = IAudioClient, IAudioCaptureClient
    clsid = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
    api.create_enumerator = lambda: CoCreateInstance(clsid, IMMDeviceEnumerator, 23)
    _cached = api
    return api
