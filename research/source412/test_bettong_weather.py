import hashlib
import io
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import bettong_weather as w


class WeatherTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=w.WORK)
        self.root = Path(self.tmp.name)
        self.data = self.root / 'data'
        (self.data / 'radius/raw').mkdir(parents=True)
        (self.data / 'source412-v2/weather').mkdir(parents=True)
        self.day = '20260901'
        self.archive = self.data / 'radius/raw/20260901.tar.gz'
        with tarfile.open(self.archive, 'w:gz') as tar:
            for c in ('00','06','12'):
                b = b'fixture'
                item = tarfile.TarInfo(f'gdas.adpsfc.t{c}z.{self.day}.bufr')
                item.size = len(b)
                tar.addfile(item, io.BytesIO(b))
        self.reader = self.data / 'source412-v2/weather-reader'
        self.reader.write_bytes(b'reader')
        self.decoder = self.root / 'decoder'
        self.decoder.write_text('#!/bin/sh\nprintf "row|1|2|3|4\\n"\n')
        self.decoder.chmod(0o700)
        self.pin = w.sha(self.archive)
        self.witness = hashlib.sha256(b'row\n' * 3).hexdigest()
        self.projection = self.data / 'source412-v2/weather/20260901.psv'
        self.write_projection('row|1|2|3|4\n' * 3)
        self.patches = [patch.object(w, 'DATA', self.data), patch.object(w, 'WORK', self.root), patch.object(w, 'DECODER', self.decoder), patch.object(w, 'inventory', return_value={self.day:['3', self.pin, self.witness]})]
        for p in self.patches: p.start()

    def tearDown(self):
        for p in reversed(self.patches): p.stop()
        self.tmp.cleanup()

    def write_projection(self, text):
        self.projection.write_text(text)
        fp = hashlib.sha256(self.reader.read_bytes() + self.pin.encode() + self.witness.encode()).hexdigest()
        self.projection.with_suffix('.sha256').write_text(fp + ' ' + w.sha(self.projection))

    def test_all_records_and_missing_cycle(self):
        result = w.compare(self.day)
        self.assertEqual(result['rows'], 3)
        self.assertEqual(result['mismatches'], 0)
        self.assertEqual(len(result['cycles']), 3)

    def test_changed_weather_value_is_recorded(self):
        self.write_projection('row|1|2|3|5\n' + 'row|1|2|3|4\n' * 2)
        result = w.compare(self.day)
        self.assertEqual(result['mismatches'], 1)
        evidence = (self.root / (self.day+'-mismatches.jsonl')).read_text()
        self.assertIn('row|1|2|3|5', evidence)

    def test_extra_projection_refused(self):
        self.write_projection('row|1|2|3|4\n' * 4)
        with self.assertRaisesRegex(ValueError, 'trailing'):
            w.compare(self.day)

    def test_changed_archive_refused(self):
        with self.archive.open('ab') as f: f.write(b'corruption')
        with self.assertRaisesRegex(ValueError, 'archive mismatch'):
            w.compare(self.day)

    def test_failed_decoder_refused(self):
        self.decoder.write_text('#!/bin/sh\nexit 2\n')
        with self.assertRaisesRegex(ValueError, 'decoder failed'):
            w.compare(self.day)


if __name__ == '__main__': unittest.main()
