"""Small synthetic cases for the extraction and release rules. No project messages."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from relay.service import command


class HandoffRegression(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        env = patch.dict(os.environ, HOME=str(base), RELAY_HOME=str(base / 'data'))
        env.start()
        self.addCleanup(env.stop)
        self.work = base / 'project'
        self.work.mkdir()
        self.sid = command({'op': 'new', 'path': str(self.work)})['id']

    def op(self, op, **args):
        return command(dict(op=op, space=self.sid, **args))

    def load(self, turns):
        f = self.work.parent / 'input.jsonl'
        f.write_text(''.join(json.dumps(dict(role=r, content=t), ensure_ascii=False) + '\n'
                             for r, t in turns), encoding='utf-8')
        self.op('import', path=str(f))
        return self.op('status')

    def test_latest_user_without_special_keywords(self):
        turns = [('user', '先看看样式'), ('user', '改用浅色背景'), ('user', '请完成排版')]
        turns.extend([('assistant', '进度更新 %d' % i) for i in range(19)])
        state = self.load(turns)
        points = state['segments'][0]['points']
        self.assertIn('请完成排版', state['withExcerpts'])
        self.assertEqual(len(set(x['id'] for x in points)), 4)
        self.assertIn('改用浅色背景', state['withExcerpts'])
        self.assertNotIn('请完成排版', state['page'])
        self.assertFalse(state['decisions'])
        self.assertEqual(self.op('show', id=points[2]['id'])['text'].splitlines()[0], '请完成排版')

    def test_progress_does_not_displace_user_even_past_scan_limit(self):
        f = self.work.parent / 'progress.jsonl'
        rows = [dict(role='user', content='请完成排版')]
        rows.extend(dict(role='assistant', phase='commentary', content='progress%d' % i)
                    for i in range(501))
        rows.append(dict(role='assistant', phase='final_answer', content='已完成排版'))
        f.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
        self.op('import', path=str(f))
        state = self.op('status')
        self.assertIn('请完成排版', state['withExcerpts'])
        self.assertIn('已完成排版', state['withExcerpts'])
        self.assertNotIn('progress', state['withExcerpts'])
        self.assertEqual([s['count'] for s in state['segments']], [2])
        self.assertTrue(self.op('timeline', query='progress500'))

    def test_two_choices_and_follow_up_survive_a_merged_window(self):
        def form(answer):
            return ('user', '<send_user_message_question_reply>' +
                    json.dumps([dict(answer=answer)]) + '</send_user_message_question_reply>')
        turns = [('user', '检查样式'), ('user', '先不要导出'), form('先提交草稿'),
                 ('assistant', '草稿已生成'), ('user', '请交付成品'),
                 ('assistant', '已导出'), ('user', '请验证成品'), form('仅本地验证'),
                 ('assistant', '已验证'), ('user', '请修复检测到的问题')]
        state = self.load(turns)
        page = state['withExcerpts']
        expected = ['先提交草稿', '请交付成品', '请验证成品', '仅本地验证', '请修复检测到的问题']
        positions = [page.index(t) for t in expected]
        self.assertEqual(positions, sorted(positions))
        self.assertTrue(all(page.count(t) == 1 for t in expected))
        self.assertFalse(state['decisions'])

    def test_local_paths_and_links_remain_private_in_published_quotes(self):
        line = 'see https://example.invalid/ref and /Users/example/private.txt'
        s = self.load([('user', line)])
        self.assertNotIn('example', s['withExcerpts'])
        self.assertIn(line, self.op('show', id=s['segments'][0]['points'][0]['id'])['text'])

    def test_answer_before_truncation(self):
        form = '<send_user_message_question_reply>' + json.dumps(
            [{'questionItemId': 'private-id', 'question': 'abc' * 95, 'answer': '先核对目录'},
             {'answer': '保留草稿'}], ensure_ascii=False) + '</send_user_message_question_reply>'
        state = self.load([('user', form)])
        page = state['withExcerpts']
        self.assertIn('先核对目录 / 保留草稿', page)
        self.assertNotIn('private-id', page)
        self.assertNotIn('先核对目录', state['page'])
        p, = state['segments'][0]['points']
        self.assertIn(form, self.op('show', id=p['id'])['text'])
        self.assertFalse(state['decisions'])

    def test_malformed_form_is_not_an_answer(self):
        state = self.load([('user', '<send_user_message_question_reply>private-id')])
        self.assertIn('请核对原文', state['withExcerpts'])
        self.assertNotIn('private-id', state['withExcerpts'])

    def test_repeated_resume_within_segment_preserves_request(self):
        turns = [('user', '接着做'), ('user', '请修复导出问题')]
        turns += [('user', '继续')] * 6 + [('assistant', '已检查导出')]
        state = self.load(turns)
        page = state['withExcerpts']
        self.assertIn('请修复导出问题', page)
        self.assertEqual(page.count('　继续 '), 1)
        self.assertIn('已检查导出', page)

    def test_bare_continue_sessions_do_not_evict_the_objective(self):
        rows = [dict(role='user', content='请修复导出问题', timestamp='2026-01-01T00:00:00Z')]
        for day in range(2, 26):
            stamp = '2026-01-%02dT00:00:00Z' % day
            rows.append(dict(role='user', content='接着做。', timestamp=stamp))
            rows.append(dict(role='assistant', content='接手回复%d' % day, timestamp=stamp))
        f = self.work.parent / 'resume.jsonl'
        f.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')
        self.op('import', path=str(f))
        page = self.op('status')['withExcerpts']
        self.assertIn('请修复导出问题', page)
        self.assertIn('接手回复25', page)  # Newest progress report stays visible.
        self.assertNotIn('接手回复24', page)

    def test_valid_revocation_still_withdraws_guides(self):
        old = self.op('write', kind='decision', text='保留草稿')['id']
        self.op('publish', guides=True, auto=True, fingerprint=self.op('status')['fingerprint'])
        paths = [self.work / p for p in ('.handoff/NOW.md', 'AGENTS.md', 'CLAUDE.md')]
        self.assertTrue(all(p.exists() for p in paths))
        self.op('write', kind='revoke', previous=old, text='撤回')
        self.assertFalse(any(p.exists() for p in paths))
        self.assertFalse(self.op('status')['published'])
        self.assertFalse(self.op('status')['decisions'])
