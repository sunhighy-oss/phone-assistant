import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from assistant.config import load
from assistant.core import Engine, route
from assistant.media import MediaCatalog, compact


class MediaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)/'Music'; self.root.mkdir()
        self.config=load(Path(self.temp.name)/'config.json')
        self.config.update(music_dir=str(self.root),speak=False)
    def tearDown(self): self.temp.cleanup()
    def write(self,name):
        p=self.root/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(b'audio'); return p
    def test_routes_polite_traditional_numbers_and_negation(self):
        for text in ['请播放《綠袖子》。','幫我放一首绿袖子','我想听绿袖子','给我播放一下绿袖子']:
            self.assertEqual(route(text),('play','绿袖子'))
        self.assertEqual(route('播放音乐'),('music_help',''))
        self.assertEqual(route('播放第十二首'),('select_number','12'))
        self.assertEqual(route('請播放全部'),('select_all',''))
        self.assertEqual(route('不要播放绿袖子')[0],'chat')
    def test_fulltext_lyrics_filters_aliases_persistence_and_deletion(self):
        song=self.write('古典/綠袖子.MP3'); song.with_suffix('.lrc').write_text('[00:01]远方有一个美丽的故事')
        cat=MediaCatalog(self.root,self.config['data_dir']); cat.scan(metadata=False)
        rows=cat.search('绿袖子'); self.assertEqual(len(rows),1)
        self.assertEqual(cat.search('远方 故事')[0]['id'],rows[0]['id'])
        cat.alias(rows[0]['id'],'绿秀子|格林斯利夫斯')
        self.assertEqual(cat.search('绿秀子')[0]['id'],rows[0]['id'])
        again=MediaCatalog(self.root,self.config['data_dir'])
        self.assertEqual(len(again.search('格林斯利夫斯',{'format':'MP3'})),1)
        self.assertEqual(again.search('绿袖子',{'format':'flac'}),[])
        song.unlink(); cat.scan(metadata=False); self.assertEqual(cat.search('绿袖子'),[])
    def test_fuzzy_suggestions_and_duplicate_titles_require_selection(self):
        self.write('A/月光奏鸣曲.mp3');self.write('B/月光奏鸣曲.mp3')
        engine=Engine(self.config)
        try:
            task={'id':'search1','text':'请播放月光奏鸣曲','mode':'text','cancel':threading.Event()}
            with patch.object(engine,'llm',side_effect=AssertionError('music must not reach LLM')),patch.object(engine.music,'play_ids') as play:
                result=engine.execute(task);self.assertIn('找到 2 首',result);play.assert_not_called()
                self.assertEqual(len(task['music_candidates']),2)
            engine.tasks[task['id']]=task
            choose={'id':'select2','text':'播放第二首','mode':'text','cancel':threading.Event()}
            with patch.object(engine.music,'play_ids',return_value='playing') as play:
                self.assertEqual(engine.execute(choose),'playing')
                play.assert_called_once_with([task['music_candidates'][1]['id']])
            with patch.object(engine.music,'play_ids',return_value='playing') as play:
                engine.execute({'id':'selectall','text':'播放全部','mode':'text','cancel':threading.Event()})
                self.assertEqual(len(play.call_args.args[0]),2)
            self.assertTrue(all(r['match']=='fuzzy' for r in engine.music.library('月光奏明曲')))
        finally: engine.close()
    def test_explicit_voice_music_never_falls_back_to_llm(self):
        self.write('月光奏鸣曲.mp3'); engine=Engine(self.config)
        try:
            with patch.object(engine,'record',return_value='月光奏明曲'), patch.object(engine,'llm',side_effect=AssertionError()),patch.object(engine.music,'play_ids') as play:
                task={'id':'voice1','mode':'voice_music','text':'','cancel':threading.Event()}
                engine.execute(task);self.assertEqual(task['music_candidates'][0]['match'],'fuzzy');play.assert_called_once()
        finally:engine.close()
    def test_music_retry_reuses_audio_full_context_and_single_hit_autoplays(self):
        import wave
        self.write('绿袖子.mp3'); engine=Engine(self.config)
        source='savedvoice'; folder=Path(self.config['data_dir'])/source;folder.mkdir()
        with wave.open(str(folder/'input.wav'),'wb') as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(b'\0\0'*16000)
        engine.tasks[source]={'id':source,'mode':'voice_music','cancel':threading.Event()}
        task={'id':'retry1','mode':'music_retry','text':source,'cancel':threading.Event()}
        try:
            with patch.object(engine,'transcribe',return_value='绿袖子') as transcribe,patch.object(engine.music,'play_ids') as play:
                engine.execute(task)
                self.assertTrue(transcribe.call_args.kwargs['full_context'])
                self.assertEqual(len(task['music_candidates']),1)
                play.assert_called_once()
        finally:engine.close()

    def test_ten_candidates_read_first_five_and_bare_number_selection(self):
        for index in range(12):self.write('曲目%02d.mp3'%index)
        engine=Engine(self.config)
        task={'id':'tenresults','text':'播放曲目','mode':'text','cancel':threading.Event()}
        try:
            with patch.object(engine,'speak') as speak,patch.object(engine.music,'play_ids') as play:
                engine.execute(task);engine.tasks[task['id']]=task
                self.assertEqual(len(task['music_candidates']),10)
                self.assertEqual(task['music_total'],12)
                text=speak.call_args.args[0]
                for row in task['music_candidates'][:5]:self.assertIn(row['title'],text)
                self.assertNotIn(task['music_candidates'][5]['title'],text)
                play.assert_not_called()
            with patch.object(engine.music,'play_ids',return_value='playing') as play:
                engine.execute({'id':'pickfive','text':'5','mode':'text','cancel':threading.Event()})
                play.assert_called_once_with([task['music_candidates'][4]['id']])
            with patch.object(engine.music,'play_ids',return_value='playing') as play:
                engine.execute({'id':'allten','text':'全部','mode':'text','cancel':threading.Event()})
                self.assertEqual(len(play.call_args.args[0]),10)
            self.assertEqual(route('一'),('select_number','1'))
        finally:engine.close()

    def test_semantic_llm_rewrites_query_but_only_real_tracks_can_match(self):
        self.write('绿袖子.mp3');engine=Engine(self.config)
        task={'id':'semantic1','text':'播放英国传统民谣','mode':'text','cancel':threading.Event()}
        try:
            with patch.object(engine,'llm',return_value='{"queries":["绿袖子"]}') as llm,patch.object(engine.music,'play_ids') as play:
                engine.execute(task)
                llm.assert_called_once()
                self.assertEqual(task['music_candidates'][0]['title'],'绿袖子')
                self.assertEqual(task['music_candidates'][0]['match'],'semantic')
                play.assert_called_once()
            second={'id':'semantic2','text':'播放外星歌单','mode':'text','cancel':threading.Event()}
            with patch.object(engine,'llm',return_value='{"queries":["不存在的歌曲"]}'),patch.object(engine.music,'play_ids') as play:
                from assistant.core import AssistantError
                with self.assertRaises(AssistantError):engine.execute(second)
                play.assert_not_called()
        finally:engine.close()

    def test_scan_metadata_combined_filters_and_cancel(self):
        self.write('song.mp3');cat=MediaCatalog(self.root,self.config['data_dir'])
        payload={'format':{'tags':{'title':'绿袖子','artist':'理查德','album':'钢琴曲','genre':'古典','date':'1990'},'duration':'123.5'}}
        from subprocess import CompletedProcess
        with patch('assistant.media.subprocess.run',return_value=CompletedProcess([],0,json.dumps(payload).encode(),b'')):
            cat.scan(metadata=True)
        self.assertEqual(len(cat.search('绿袖子 理查德',{'album':'钢琴','year':'1990'})),1)
        cancel=threading.Event();cancel.set()
        with self.assertRaises(ValueError): cat.scan(cancel=cancel)
        self.assertEqual(len(cat.search('绿袖子')),1)

    def test_exact_duplicate_cleanup_retains_versions_and_can_restore(self):
        first=self.write('A/song.mp3');second=self.write('B/song.mp3');other=self.write('C/song.mp3')
        other.write_bytes(b'other version')
        cat=MediaCatalog(self.root,self.config['data_dir']);cat.scan(metadata=False)
        rows=cat.search('song');cat.alias(rows[0]['id'],'自定义别名')
        report=cat.prune_duplicates()
        self.assertEqual(report['moved'],1)
        self.assertEqual(len(cat.search('song')),2)
        self.assertTrue(other.exists())
        self.assertEqual(cat.restore_last()['restored'],1)
        self.assertTrue(first.exists() and second.exists())
        self.assertEqual(len(cat.search('song')),3)
        self.assertEqual(len(cat.search('自定义别名')),1)

    def test_voice_e_selects_first_only_while_waiting_for_valid_list(self):
        self.write('A/月光.mp3');self.write('B/月光.mp3')
        engine=Engine(self.config)
        task={'id':'e-list','text':'播放月光','mode':'text','cancel':threading.Event()}
        try:
            engine.execute(task);engine.tasks[task['id']]=task
            voice={'id':'e-pick','text':'','mode':'voice_music','cancel':threading.Event()}
            with patch.object(engine,'record',return_value='E'),patch.object(engine,'llm',side_effect=AssertionError('must not chat')),patch.object(engine.music,'play_ids',return_value='playing') as play:
                self.assertEqual(engine.execute(voice),'playing')
                play.assert_called_once_with([task['music_candidates'][0]['id']])
                self.assertEqual(voice['selection_trace']['alias'],'E -> 1')
                self.assertEqual(voice['text'],'E')
            self.assertFalse(engine.awaiting_music_choice)
            ordinary={'id':'ordinary-e','text':'','mode':'voice','cancel':threading.Event()}
            with patch.object(engine,'record',return_value='E'),patch.object(engine,'llm',return_value='ordinary input') as llm,patch.object(engine.music,'play_ids') as play:
                engine.execute(ordinary);llm.assert_called_once();play.assert_not_called()
        finally:engine.close()

    def test_only_one_result_autoplays_and_clears_pending_selection(self):
        self.write('绿袖子.mp3');engine=Engine(self.config)
        task={'id':'only-one','text':'绿袖子','mode':'library','cancel':threading.Event()}
        try:
            with patch.object(engine.music,'play_ids',return_value='playing') as play:
                self.assertEqual(engine.execute(task),'playing')
                play.assert_called_once_with([task['music_candidates'][0]['id']])
                self.assertIsNone(engine.pending_music)
                self.assertFalse(engine.awaiting_music_choice)
        finally:engine.close()
