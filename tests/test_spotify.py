from unittest import TestCase
from unittest.mock import Mock, patch

from jesse import spotify
from jesse.computer import perform
from jesse.desktop_pointer import pointer_mode


class SpotifyControls(TestCase):
    def test_existing_player_clicked_once_even_if_title_stays_the_same(self):
        with patch("jesse.computer.automate", return_value={"state":"clicked","label":"Volgende"}) as ui:
            reply, artifact = perform(("spotify", "Volgend nummer", "next"), None)
        ui.assert_called_once_with({"action":"spotify","transport":"next"})
        self.assertIn("geklikt", reply)
        self.assertIn("nog niet bevestigd", reply)
        self.assertIsNone(artifact)
        self.assertEqual(pointer_mode("spotify"), "follow")

    def test_launch_once_then_inspect_same_request(self):
        with patch.object(spotify.installed, "find", return_value=None), patch.object(spotify, "open_chrome") as chrome:
            ui = Mock(side_effect=[{"state":"absent"}, {"state":"changed","title":"Nieuw nummer"}])
            self.assertIn("Nieuw nummer", spotify.control("next", ui, Mock()))
            chrome.assert_called_once_with("https://open.spotify.com/")
            self.assertEqual(ui.call_count, 2)

    def test_pause_absent_and_ambiguous_never_open_another_player(self):
        with patch.object(spotify.installed, "find") as find, patch.object(spotify, "open_chrome") as chrome:
            for direction, state in (("pause","absent"), ("next","ambiguous"), ("resume","login")):
                ui = Mock(return_value={"state":state})
                spotify.control(direction, ui, Mock())
                ui.assert_called_once()
            find.assert_not_called()
            chrome.assert_not_called()

    def test_stop_before_player_launch(self):
        check = Mock(side_effect=[None, InterruptedError()])
        with patch.object(spotify.installed, "find") as find, self.assertRaises(InterruptedError):
            spotify.control("next", Mock(return_value={"state":"absent"}), check)
        find.assert_not_called()
