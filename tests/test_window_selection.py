import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(sys.platform == 'darwin', 'Swift geometry tests require macOS')
class WindowSelectionTests(unittest.TestCase):
    def test_real_selector_rejects_strips_stale_and_ambiguous_windows(self):
        source = Path(__file__).parents[1] / 'companion/native_source/WindowSelection.swift'
        fixture = '''import Foundation
import CoreGraphics
let main = CGRect(x: 0, y: 33, width: 1728, height: 1084)
let strip = CaptureWindow(id: 1, bounds: CGRect(x: 0, y: 33, width: 1728, height: 32), title: "")
let content = CaptureWindow(id: 2, bounds: main, title: "Work")
let focus = PreferredWindow(bounds: main, title: "Work")
precondition(WindowSelection.select([strip, content], preferred: [focus]) == 2)
precondition(WindowSelection.select([content, strip], preferred: [focus]) == 2)
precondition(WindowSelection.select([strip, content], preferred: []) == nil)
precondition(WindowSelection.select([content], preferred: []) == 2)
let duplicate = CaptureWindow(id: 3, bounds: main, title: "Work")
precondition(WindowSelection.select([content, duplicate], preferred: [focus]) == nil)
let moved = PreferredWindow(bounds: main.offsetBy(dx: 20, dy: 0), title: "Work")
precondition(WindowSelection.select([content], preferred: [moved]) == nil)
let secondary = CaptureWindow(id: 4, bounds: main.offsetBy(dx: -1920, dy: 0), title: "Other")
precondition(WindowSelection.select([content, secondary], preferred: [PreferredWindow(bounds: secondary.bounds, title: "Other"), focus]) == 4)
let tolerance = PreferredWindow(bounds: main.offsetBy(dx: 1, dy: 0), title: "Work")
precondition(WindowSelection.select([strip, content], preferred: [tolerance]) == 2)
print("8 window-selection regressions passed")
'''
        with tempfile.TemporaryDirectory() as root:
            root = Path(root); (root/'main.swift').write_text(fixture)
            result = subprocess.run(['/usr/bin/swiftc',str(source),str(root/'main.swift'),'-module-cache-path',str(root/'cache'),'-o',str(root/'test')],capture_output=True,text=True,timeout=90)
            self.assertEqual(result.returncode,0,result.stderr)
            run = subprocess.run([str(root/'test')],capture_output=True,text=True,timeout=10)
            self.assertEqual(run.returncode,0,run.stderr)
            self.assertIn('8 window-selection',run.stdout)
