import unittest
from unittest.mock import Mock, patch

from jesse.desktop_pointer import DesktopPointer, pointer_mode


class DesktopPointerTests(unittest.TestCase):
    def test_overlapping_actions_restore_previous_mode_and_handle_failure(self):
        helper = Mock()
        helper.poll.return_value = None
        with patch("jesse.desktop_pointer.subprocess.Popen", return_value=helper) as start:
            pointer = DesktopPointer("JesseAI.exe")
            with pointer.during(pointer_mode("website")):
                with pointer.during(pointer_mode("control")):
                    pass
            with self.assertRaises(RuntimeError), pointer.during("launch"):
                raise RuntimeError("Windows could not open the app")
            start.assert_called_once()
            self.assertEqual([c.args[0] for c in helper.stdin.write.call_args_list],
                             [b"chrome\n", b"follow\n", b"chrome\n", b"idle\n", b"launch\n", b"hide\n"])
            pointer.close()
            helper.stdin.close.assert_called_once()

    def test_inactive_and_disabled_pointer(self):
        with patch("jesse.desktop_pointer.subprocess.Popen") as start:
            pointer = DesktopPointer("JesseAI.exe", enabled=False)
            with pointer.during("follow"):
                pass
            pointer.configure(True)
            for kind in ("capture", "windows", "list_files", "help", "recycle", "shutdown"):
                with pointer.during(pointer_mode(kind)):
                    pass
            start.assert_not_called()
