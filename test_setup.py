"""Run with python -m unittest test_setup. No footage or optional models needed."""
import unittest
from unittest.mock import patch

import cv2 as cv
import numpy as np

from recognition import associated_body, read_identity
from scoreboard import SLOTS, find_banner, read_roster
from vision import suggestions


def broadcast():
    image = np.zeros((720, 1280, 3), dtype=np.uint8)
    for i, slot in enumerate(SLOTS):
        x = round(slot * image.shape[1])
        tint = (10, 5, 175) if i < 3 else (180, 10, 10)
        image[60:94, x-31:x+31] = tint
        for left in range(x-15, x+14, 8):
            image[70:83, left:left+6] = 243
    return image


class Setup(unittest.TestCase):
    def test_all_six_slots_required(self):
        image = broadcast()
        self.assertEqual([r[4] for r in find_banner(image)], ['red']*3+['blue']*3)
        self.assertIsNotNone(find_banner(image[::-1].copy()))
        image[:, :130] = 0
        self.assertIsNone(find_banner(image))

    @patch('scoreboard.model', return_value=object())
    @patch('scoreboard.read_bumper')
    def test_confirm_digits_and_reject_duplicates(self, read, model):
        image = broadcast()
        numbers = ['123', '234', '345', '456', '567', '678']
        read.side_effect = [(team, .97, 'digits') for team in numbers for _ in range(2)]
        self.assertEqual(read_roster(image), {'red':numbers[:3], 'blue':numbers[3:]})
        read.side_effect = [('123', .99, 'digits')]*4
        self.assertIsNone(read_roster(image))
        read.side_effect = [('123', .99, 'digits'), ('128', .99, 'digits'), None]
        self.assertIsNone(read_roster(image))

    @patch('vision.read_roster')
    @patch('vision.locate', return_value=[])
    def test_manual_override_and_legacy_client(self, locate, read):
        frame = cv.imencode('.jpg', np.zeros((100,200,3), np.uint8))[1].tobytes()
        roster = {'1234':'red'}
        self.assertIsInstance(suggestions(frame), list)
        self.assertEqual(suggestions(frame, roster, with_banner=True),
                         dict(bumpers=[], roster=None))
        self.assertEqual(locate.call_args.args[1], roster)
        read.assert_not_called()

    def test_unambiguous_chassis(self):
        strip = (90, 130, 55, 20)
        body = (100, 100, 100, 100, .9)
        self.assertEqual(associated_body(strip, [body]), body)
        self.assertIsNone(associated_body(strip, [body, (80,100,100,100,.9)]))
        self.assertIsNone(associated_body((90,60,55,20), [body]))

    @patch('recognition.read_bumper')
    def test_chassis_fallback_requires_consensus(self, read):
        def identify():
            return read_identity(None,None,(90,130,55,20),(100,100,100,100,.9),'blue',{})
        number = ('456', .97, 'digits')
        read.side_effect = [None, number, None, number]
        self.assertEqual(identify(), ('456', .97, 'body'))
        read.side_effect = [None, number, None, None]
        self.assertIsNone(identify())
        read.side_effect = [None, number, ('458', .99, 'digits'), number]
        self.assertIsNone(identify())
        read.side_effect = [number]
        self.assertEqual(identify(), number)


if __name__ == '__main__':
    unittest.main()
