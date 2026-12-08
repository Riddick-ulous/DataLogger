import unittest

from services.mdf.capture_queue import CaptureOverflow, CaptureQueue


class CaptureQueueTest(unittest.TestCase):
    def test_fifo_and_explicit_rejection(self):
        queue = CaptureQueue(2)
        queue.submit((1,))
        queue.submit((2,))
        with self.assertRaises(CaptureOverflow):
            queue.submit((3,))
        self.assertEqual(queue.peak_depth, 2)
        self.assertEqual(queue.rejected_blocks, 1)
        self.assertEqual(queue.receive(), (1,))
        self.assertEqual(queue.receive(), (2,))
        queue.close()
        self.assertIsNone(queue.receive())

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            CaptureQueue(0)
        with self.assertRaises(ValueError):
            CaptureQueue(1).submit(None)
