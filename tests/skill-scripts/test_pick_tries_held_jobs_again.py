"""fetch_posting.py --pick and jobs held because their site didn't answer, or marked "open again", with made-up sites and the
made-up profile.

    python -m unittest discover -s tests/skill-scripts
"""
import datetime as dt
import io
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True  # no __pycache__ in the skill folder
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'internship-application' / 'scripts'))
import fetch_posting as fp  # noqa: E402
import find_internships as fi  # noqa: E402

PROFILE = json.loads((ROOT / 'tests' / 'made-up-profile.json').read_text(encoding='utf-8'))


class TriesDownSitesAgain(unittest.TestCase):
    """A job held because its site didn't answer is tried again after a few days; the user's own holds are left alone."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(fi.unlock_queue)
        self.jobs = Path(self.dir.name, 'jobs.txt')
        Path(self.dir.name, 'profile.json').write_text(json.dumps(PROFILE), encoding='utf-8')
        self.old, self.today = (dt.date.today() - dt.timedelta(days=5)).isoformat(), dt.date.today().isoformat()

    def pick(self, lines, answers, n=5, rows=()):
        """(companies picked, links read, jobs.txt) with each site answering as `answers` says: an error, or None for a page only the
        browser can read."""
        self.jobs.write_text('\n'.join(f'https://{host}/jobs/{i}  # {c} | Software Engineer Intern | Springfield, IL | posted 2026-12-01 | fame 4{tag}'
                                       for i, (c, host, tag) in enumerate(lines)) + '\n', encoding='utf-8')
        read = []

        def fetch_item(number, url, out_dir, status, known, *rest):
            read.append(url)
            self.known = known
            return {'url': url, 'ok': False, 'error': answers.get(url.split('/')[2]) or 'not a site with public job data here. Open it in the browser.'}, None
        args = mock.Mock(jobs=str(self.jobs), pick=n, out_dir=str(Path(self.dir.name, f'out{time.monotonic_ns()}')), refill=False, profile=str(Path(self.dir.name, 'profile.json')))
        said = io.StringIO()
        with mock.patch.object(fp, 'fetch_item', fetch_item), mock.patch('sys.stdout', said):
            fp.pick_batch(args, fp.user_status(PROFILE), list(rows), None)
        fi.unlock_queue()
        self.out = json.loads(said.getvalue())
        return [p['company'] for p in self.out['picks']], read, self.jobs.read_text(encoding='utf-8')

    def test_a_site_that_answers_again_is_picked(self):
        for words in (f'site did not load {self.old}', f'careers site down {self.old}', f'iCIMS down (504) {self.old}, retry later', 'site not responding'):
            picked, _, text = self.pick([('Contoso', 'careers.example.com', f' | picked {self.old} | held: {words}')], {})
            self.assertEqual(picked, ['Contoso'], words)
            self.assertNotIn('held:', text)

    def test_a_recent_hold_and_the_users_own_wait(self):
        lines = [('Contoso', 'careers.example.com', f' | held: site did not load {self.today}'), ('Fabrikam', 'jobs.example.com', ' | held: by you until 2027-07-01'),
                 ('Adatum', 'adatum.example.com', f' | held: posting shows only a sign-in page {self.old}')]
        picked, read, text = self.pick(lines, {})
        self.assertEqual((picked, read, text.count('held:')), ([], [], 3))
        self.assertEqual(self.out['passed_over'], {'site was down': 1, 'held by you': 2})

    def test_a_site_still_down_waits_again_and_takes_no_place(self):
        hold, error = f' | held: site did not load {self.old}', "couldn't connect (getaddrinfo failed). Open it in the browser."
        lines = [('Contoso', 'careers-contoso.icims.com', hold), ('Fabrikam', 'careers-fabrikam.icims.com', hold), ('Adatum', 'careers.example.com', '')]
        picked, read, text = self.pick(lines, {'careers-contoso.icims.com': error, 'careers-fabrikam.icims.com': error})
        self.assertEqual((picked, len(read)), (['Adatum'], 2))  # one answer speaks for the whole site
        self.assertEqual(text.count(f'| held: site did not load {self.today}'), 2)

    def test_a_reopened_job_is_read_without_its_skipped_row(self):
        row = {'id': 'A1', 'company': 'Contoso', 'role': 'Software Engineer Intern', 'status': 'Skipped', 'location': '', 'date_added': '2026-11-01', 'posting_url': ''}
        for tag, known in ((' | open again', []), ('', [row])):
            self.pick([('Contoso', 'careers.example.com', tag)], {}, rows=[row])
            self.assertEqual(self.known, known, tag)


if __name__ == '__main__':
    unittest.main()
