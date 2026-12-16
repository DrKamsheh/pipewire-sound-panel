#!/usr/bin/env python3
"""Sound: one window with two tabs, Volume (mixer) and Noise Cancelling.

    python3 sound.py            opens on the Volume tab
    python3 sound.py --noise    opens on the Noise Cancelling tab
"""
import os
import sys

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gio, GLib  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mixer import MixerPage  # noqa: E402
from noise import NoisePage  # noqa: E402

APP_ID = 'io.github.drkamsheh.SoundPanel'


class SoundWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title='Sound',
                         default_width=640, default_height=820)
        self.stack = Adw.ViewStack()
        self.noise = NoisePage()
        self.mixer = MixerPage(lambda: self.show_tab('noise'))
        self.stack.add_titled_with_icon(self.mixer, 'volume', 'Volume',
                                        'multimedia-volume-control-symbolic')
        self.stack.add_titled_with_icon(self.noise, 'noise', 'Noise Cancelling',
                                        'audio-input-microphone-symbolic')
        self.stack.connect('notify::visible-child-name', self._tab_changed)

        header = Adw.HeaderBar()
        header.set_title_widget(Adw.ViewSwitcher(
            stack=self.stack, policy=Adw.ViewSwitcherPolicy.WIDE))
        view = Adw.ToolbarView()
        view.add_top_bar(header)
        view.set_content(self.stack)
        self.set_content(view)
        self.connect('close-request', self._closing)

    def show_tab(self, name):
        self.stack.set_visible_child_name(name)

    def _tab_changed(self, *_):
        tab = self.stack.get_visible_child_name()
        self.noise.set_active(tab == 'noise')
        self.mixer.set_active(tab == 'volume')

    def _closing(self, *_):
        self.noise.shutdown()
        self.mixer.shutdown()
        return False


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID,
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.add_main_option('noise', 0, GLib.OptionFlags.NONE,
                             GLib.OptionArg.NONE,
                             'Open on the Noise Cancelling tab', None)

    def do_command_line(self, cmd):
        opts = cmd.get_options_dict().end().unpack()
        win = self.get_active_window()
        if win is None:
            win = SoundWindow(self)
        win.show_tab('noise' if opts.get('noise') else 'volume')
        win._tab_changed()
        win.present()
        return 0


if __name__ == '__main__':
    sys.exit(App().run(sys.argv))
