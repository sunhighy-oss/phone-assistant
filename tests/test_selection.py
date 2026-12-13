import array
import tempfile
import unittest
import wave
from pathlib import Path
from assistant.selection import choice,trim_audio
from assistant.core import route

class SelectionTests(unittest.TestCase):
    def test_repeats_are_collapsed_but_conflicting_choices_are_not_guessed(self):
        self.assertEqual(choice('九，九。'),('9',[9]))
        self.assertEqual(route('九，十，十')[0],'select_ambiguous')
        self.assertEqual(route('九十十')[0],'select_ambiguous')
        self.assertEqual(route('9。'),('select_number','9'))
        self.assertEqual(route('第九首'),('select_number','9'))
        self.assertEqual(choice('九，五')[0],'ambiguous')
        self.assertEqual(choice('九十九')[0],'99')
        self.assertIsNone(choice('九首诗')[0])
    def test_choice_silence_trim_preserves_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            original=Path(tmp)/'input.wav';target=Path(tmp)/'selection.wav'
            sound=array.array('h',[0]*16000+[2000,-2000]*4000+[0]*72000)
            with wave.open(str(original),'wb') as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(sound.tobytes())
            before=original.read_bytes();report=trim_audio(original,target)
            self.assertLess(report['trimmed_s'],2)
            self.assertEqual(original.read_bytes(),before)
