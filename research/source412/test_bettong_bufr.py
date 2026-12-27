import unittest
from unittest.mock import patch

import bettong_bufr as reader


class BufrWitnessTest(unittest.TestCase):
    def test_three_pinned_raw_reports(self):
        result = reader.run()
        self.assertEqual([r['subset'] for r in result['rows']], [909, 911, 913])
        for row in result['rows']:
            self.assertEqual(row['field_mismatches'], [])
            self.assertTrue(row['location_matches'])
            self.assertTrue(row['packet_bytes_match'])
            self.assertEqual(row['decoded'], row['retained'])

    def test_refuses_bad_pinned_input(self):
        with patch.object(reader, 'digest', return_value='wrong'):
            with self.assertRaisesRegex(ValueError, 'digest mismatch'):
                reader.run()

    def test_rejects_malformed_message_and_subset(self):
        for msg in (b'', b'BUFR' + bytes(30), b'not BUFR'):
            with self.assertRaises(ValueError):
                reader.decode_message(msg)
        with self.assertRaises(ValueError):
            reader.subset(b'\x00\x05\x00', {}, {})

    def test_rejects_unknown_dictionary_token(self):
        with self.assertRaisesRegex(ValueError, 'unknown dictionary token'):
            reader.subset(b'\x00\x03\x00', {}, {'NC000101': ['NOPE']})


if __name__ == '__main__':
    unittest.main()
