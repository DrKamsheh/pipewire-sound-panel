"""Minimal PulseAudio-API recorder for the routing test (like most desktop apps).

    pa_record.py <client-name> <source-name or -> <seconds>
"""
import ctypes, sys, time
pa = ctypes.CDLL('libpulse-simple.so.0')
class Spec(ctypes.Structure):
    _fields_ = [('format', ctypes.c_int), ('rate', ctypes.c_uint32), ('channels', ctypes.c_uint8)]
spec, err = Spec(3, 48000, 1), ctypes.c_int()
dev = None if sys.argv[2] == '-' else sys.argv[2].encode()
pa.pa_simple_new.restype = ctypes.c_void_p
s = pa.pa_simple_new(None, sys.argv[1].encode(), 2, dev, b'rec', ctypes.byref(spec), None, None, ctypes.byref(err))
if not s:
    sys.exit(f'FAILED to start (pa error {err.value})')
buf, end = ctypes.create_string_buffer(9600), time.time() + float(sys.argv[3])
while time.time() < end:
    pa.pa_simple_read(ctypes.c_void_p(s), buf, 9600, ctypes.byref(err))
pa.pa_simple_free(ctypes.c_void_p(s))
