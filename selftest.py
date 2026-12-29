"""Local regression checks; Whisper is deliberately simulated, not benchmarked."""
import csv, json, os, struct, subprocess, sys, tempfile, threading, time, types, unittest, wave
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw,ImageFont
import slide_detection
import core
import glossary
import batch
import ai_export
import zipfile
from ui_theme import PALETTES
from pathlib import Path

class Tests(unittest.TestCase):

    def test_lecture_logo_geometry_contract(self):
        root=Path(__file__).resolve().parent
        svg=(root/'lecture-icon.svg').read_text(encoding='utf-8')
        self.assertIn('viewBox="0 0 1024 1024"',svg)
        self.assertIn('fill="#050505"',svg)
        self.assertIn('fill="#F5F5F5"',svg)
        self.assertIn('<circle cx="756.120805" cy="740" r="82" fill="#DC646E"/>',svg)
        self.assertAlmostEqual(756.120805-82-626.120805,48)
        self.assertAlmostEqual(185.879195+756.120805+82,1024)

    def test_hx_noire_theme_contract(self):
        self.assertEqual(PALETTES['dark']['BG'],'#050505')
        self.assertEqual(PALETTES['dark']['ACCENT'],'#DC646E')
        self.assertEqual(PALETTES['light']['BG'],'#F2F2F2')
        self.assertEqual(PALETTES['light']['PRIMARY'],'#9D404A')
        self.assertEqual(set(PALETTES),{'dark','light'})
        tokens=json.loads((Path(__file__).resolve().parent/'design-system'/'tokens.json').read_text(encoding='utf-8'))
        self.assertEqual(PALETTES['dark']['BG'],tokens['themes']['dark']['background'])
        self.assertEqual(PALETTES['light']['PRIMARY'],tokens['themes']['light']['primary'])
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(prefix='lecture-tests-');cls.base=Path(cls.tmp.name)
        cls.video=cls.base/'тест лекция.mp4';cls.noaudio=cls.base/'без звука.mp4'
        ff=core.ffmpeg()
        font_path=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'arial.ttf' if os.name=='nt' else Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
        font=ImageFont.truetype(str(font_path),22) if font_path.is_file() else ImageFont.load_default()
        slides=[]
        for i,bg in enumerate(('#f4f4f0','#c4d6f0','#d98989')):
            image=Image.new('RGB',(640,360),bg);draw=ImageDraw.Draw(image)
            draw.text((38,28),f'LECTURE SLIDE {i+1}',font=font,fill='#17243a')
            for j,y in enumerate((105,150,195,240,285)):
                draw.text((55,y),f'{j+1}. Scientific lecture content and terminology',font=font,fill='#17243a')
            path=cls.base/f'slide-{i}.jpg';image.save(path,quality=95);slides.append(path)
        args=[ff,'-hide_banner','-loglevel','error','-y']
        for path in slides:args+=['-loop','1','-framerate','5','-t','5','-i',str(path)]
        args+=['-f','lavfi','-i','sine=frequency=440:duration=15','-filter_complex','[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]','-map','[v]','-map','3:a','-c:v','libx264','-threads','2','-c:a','aac',str(cls.video)]
        subprocess.run(args,check=True)
        subprocess.run([ff,'-hide_banner','-loglevel','error','-y','-i',str(cls.video),'-an','-c:v','copy',str(cls.noaudio)],check=True)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def run_job(self,video=None,root=None,opt=None,stop=None,log=lambda _:None):
        return core.process(video or self.video,root or self.base/self._testMethodName,opt or core.Options(transcript=False,auto_detect=False),stop or threading.Event(),lambda *_:None,log,isolate=False)
    def test_review_uses_text_and_visual_not_numbers_alone(self):
        from slide_review import compare_pages
        np=core.np;cv2=core.cv2
        im=Image.new('RGB',(480,270),'white');d=ImageDraw.Draw(im)
        for y in range(25,240,26):d.text((30,y),'Scientific classification and biology of fish',fill='black')
        a=core.signature(np.array(im))
        b=cv2.warpAffine(a,np.float32([[1,0,1],[0,1,1]]),(480,270),borderMode=cv2.BORDER_REPLICATE)
        text='Scientific classification and biology of fish population 10'
        self.assertIsNotNone(compare_pages(a,b,text,text))
        self.assertIsNone(compare_pages(a,b,text,text.replace('10','20')))
        changed=im.copy();ImageDraw.Draw(changed).rectangle((220,80,440,230),fill='red')
        self.assertIsNone(compare_pages(a,core.signature(np.array(changed)),text,text))

    def test_office_dialog_is_not_scientific_activation(self):
        from slide_review import dialog_text
        self.assertTrue(dialog_text('Мастер активации Microsoft Office'))
        self.assertFalse(dialog_text('Активация фермента и энергетический обмен'))

    def test_pdf_menu_needs_visual_match_and_toolbar(self):
        from slide_review import popup_relation
        np=core.np
        a=np.full((270,480,3),255,np.uint8);b=a.copy();b[100:150,100:170]=220
        ta='редактировать преобразовать scientific biology and physiology of fish and cell'
        self.assertIsNotNone(popup_relation(a,b,ta,ta+' копировать текст'))
        self.assertIsNone(popup_relation(a,b,'scientific physiology of fish','scientific physiology of fish копировать текст'))
        self.assertIsNone(popup_relation(a,np.zeros_like(b),ta,ta+' копировать текст'))

    def test_local_word_dialog_requires_geometry_and_independent_labels(self):
        from slide_review import local_word_dialog_box, word_save_dialog, suspected_near_duplicate
        np=core.np
        a=np.full((270,480,3),255,np.uint8);b=a.copy();b[90:155,110:360]=190
        text='Scientific classification and biology of fish with detailed comparative anatomical characteristics and measurements'
        self.assertIsNotNone(local_word_dialog_box(a,b,text,text))
        changed=b.copy();changed[0:30]=0
        self.assertIsNone(local_word_dialog_box(a,changed,text,text))
        self.assertTrue(word_save_dialog('Microsoft Word Вы хотите сокрамить изменения? Не сохранять Отмена'))
        self.assertFalse(word_save_dialog('Microsoft Word: учебное пособие; отмена действия'))
        self.assertFalse(word_save_dialog('Сохранить изменения, не сохранять, отмена'))
        tiny=a.copy();tiny[100:102,100:102]=0
        self.assertTrue(suspected_near_duplicate(a,tiny,text+' 10',text+' 11'))
        self.assertFalse(suspected_near_duplicate(a,b,text,text))

    def test_local_word_dialog_review_preserves_unknown_box(self):
        np=core.np
        folder=self.base/self._testMethodName;folder.mkdir()
        a=np.full((270,480,3),255,np.uint8);b=a.copy();b[90:155,110:360]=190
        text='Scientific classification and biology of fish with detailed comparative anatomical characteristics and measurements'
        rows=[]
        for i,arr in enumerate((a,b)):
            path=folder/f'{i}.jpg';Image.fromarray(arr).save(path,quality=100);rows.append((i,path))
        for marker,expected in [('Microsoft Word изменения Не сохранять Отмена',1),('Новая учебная схема',2)]:
            out=folder/str(expected);out.mkdir()
            def read(exe,langs,path,stop):return marker if path.name=='popup.png' else text
            with patch.object(core,'ocr_engine',return_value=('fake','rus')),patch.object(core,'slide_ocr',side_effect=read):
                kept=core.review_slide_candidates(rows,out,threading.Event(),lambda *_:None,lambda _:None)
            report=core.read_json(out/'slide_review.json')
            self.assertEqual(len(kept),expected)
            self.assertEqual(len(report['removed']),2-expected)
            self.assertEqual(len(report['suspected_occlusions']),expected-1)
            self.assertTrue(all(path.exists() for _,path in rows))

    def test_native_border_crop_duplicate_preserves_new_content(self):
        from slide_review import border_crop_duplicate
        np=core.np
        im=Image.new('RGB',(640,360),'white');d=ImageDraw.Draw(im)
        for y in range(30,320,26):d.text((20,y),'Biology of fish and comparative anatomy, population 10',fill='black')
        a=np.array(im);b=np.pad(a,((0,0),(4,0),(0,0)),constant_values=255)
        text='Biology of fish and comparative anatomy population and classification of organisms from the scientific lecture 10'
        self.assertIsNotNone(border_crop_duplicate(a,b,text,text))
        self.assertIsNotNone(border_crop_duplicate(a,b,text,text+' 2'))
        self.assertIsNone(border_crop_duplicate(a,b,text,text.replace('10','11')))
        changed=b.copy();changed[90:98,90:98]=0
        self.assertIsNone(border_crop_duplicate(a,changed,text,text))
        edge=b.copy();edge[100:120,1:3]=0
        self.assertIsNone(border_crop_duplicate(a,edge,text,text))
        self.assertIsNone(border_crop_duplicate(a,a,text,text))

    def test_observed_terms_require_local_evidence_and_flags_are_audit_only(self):
        rows=[(10,12,'Посклеочные структуры, синститети.'),(100,102,'фитоплангтон'),
              (200,202,'Речь на русском 진행а.'),(220,221,'севрюга, севрюга,'),
              (222,222.02,'севрюга, севрюга,'),(400,402,'синститети')]
        fixed,audit=glossary.correct_transcript_terms(rows,[(0,'Постклеточные структуры. Синцитии.'),(50,'Другой раздел')])
        self.assertEqual(fixed[0][2],'Постклеточные структуры, синцитии.')
        self.assertEqual(fixed[1],rows[1])
        self.assertEqual(fixed[-1],rows[-1])
        self.assertEqual(len(audit),2)
        flags=glossary.transcript_review_flags(fixed,'ru')
        self.assertEqual([x['start'] for x in flags],[200.,222.])
        self.assertEqual(fixed[2],rows[2])
        self.assertEqual(fixed[4],rows[4])
        self.assertFalse(glossary.transcript_review_flags([(0,2,'Scientific terminology 한국어')],'en'))

    def test_context_term_correction_keeps_raw_and_ambiguous(self):
        rows=[(10,12,'Красный костный мозг.'),(15,18,'красный постный мост'),(100,103,'эпиталяльная ткань'),
              (200,202,'избыток углекислого гада, дефицит кислорода'),(400,403,'красный постный мост')]
        before=list(rows)
        fixed,audit=glossary.correct_transcript_terms(rows,[(100,'Эпителиальная ткань')])
        self.assertEqual(rows,before)
        self.assertEqual(fixed[1][2],'красный костный мозг')
        self.assertEqual(fixed[2][2],'эпителиальная ткань')
        self.assertIn('углекислого газа',fixed[3][2])
        self.assertEqual(fixed[4],rows[4])
        self.assertEqual(len(audit),3)
        self.assertEqual([(a,b) for a,b,_ in fixed],[(a,b) for a,b,_ in rows])

    def test_office_crop_does_not_trim_plain_slide(self):
        np=core.np
        frame=np.full((540,960,3),255,np.uint8)
        self.assertIsNone(slide_detection.office_page(frame))

    @unittest.skipUnless(os.name=='nt','Windows sharing violation semantics')
    def test_atomic_retries_transient_lock(self):
        target=self.base/'atomic_locked.json'
        target.write_text('old',encoding='utf-8')
        original=Path.replace
        attempts=[]
        def temporarily_locked(src,dst):
            attempts.append(src)
            if len(attempts)<3:raise PermissionError('temporary sharing violation')
            return original(src,dst)
        with patch.object(Path,'replace',temporarily_locked),patch('core.time.sleep'):
            core.atomic(target,'new')
        self.assertEqual(len(attempts),3)
        self.assertEqual(target.read_text(encoding='utf-8'),'new')
        self.assertFalse(target.with_name(target.name+'.tmp').exists())

    def test_retry_io_does_not_retry_other_errors(self):
        attempts=[]
        def failed():
            attempts.append(1)
            raise OSError(28,'disk full')
        with self.assertRaises(OSError):core.retry_io(failed)
        self.assertEqual(len(attempts),1)

    def test_page_region_rejects_webcam_after_slide_disappears(self):
        np=core.np
        image=Image.new('RGB',(960,540),(25,29,37));d=ImageDraw.Draw(image)
        d.rectangle((220,92,740,480),fill=(250,250,242))
        for y in range(120,450,50):d.text((245,y),'Scientific slide content',fill=(5,5,5))
        frame=np.array(image)
        candidates=slide_detection.page_rectangles(frame)
        self.assertTrue(candidates)
        crop=candidates[0]['crop']
        self.assertIsNotNone(slide_detection.validate_frame_region(frame,crop,'page'))
        webcam=Image.new('RGB',(960,540),(25,29,37));d=ImageDraw.Draw(webcam)
        d.rectangle((220,92,740,480),fill=(48,100,150))
        d.ellipse((380,140,560,335),fill=(190,145,115))
        d.rectangle((700,92,740,480),fill='white')
        self.assertIsNone(slide_detection.validate_frame_region(np.array(webcam),crop,'page'))

    def test_dedup_aligns_small_shift_not_real_slide_change(self):
        np=core.np;cv2=core.cv2
        im=Image.new('RGB',(480,270),'white');d=ImageDraw.Draw(im)
        for y in range(30,230,25):
            d.rectangle((50,y,350,y+5),fill='black')
        a=core.signature(np.array(im))
        b=cv2.warpAffine(a,np.float32([[1,0,3],[0,1,-2]]),(480,270),borderMode=cv2.BORDER_REPLICATE)
        self.assertTrue(core.same_slide(a,b,.008,True))
        changed=a.copy();changed[120:165,80:380]=(60,100,140)
        self.assertFalse(core.same_slide(a,changed,.008,True))

    def test_recover_active_internal_gap_without_replacing_rows(self):
        np=core.np;calls=[]
        class Model:
            def transcribe(self,samples,**kwargs):
                calls.append(kwargs['vad_filter'])
                seg=types.SimpleNamespace(start=2.,end=5.,text='Восстановленная речь',words=None,avg_logprob=-.2,no_speech_prob=.1)
                return iter([seg]),None
        pcm=np.full(25*16000,.02,dtype=np.float32)
        rows=[[0.,5.,'first'],[20.,25.,'last']]
        result=core.recover_speech_gaps(Model(),pcm,rows,0,0,25,25,'ru',threading.Event(),lambda _:None)
        self.assertEqual(result,[[0.,5.,'first'],[7.,10.,'Восстановленная речь'],[20.,25.,'last']])
        self.assertEqual(calls,[True])
        self.assertEqual(core.recover_speech_gaps(Model(),np.zeros_like(pcm),rows,0,0,25,25,'ru',threading.Event(),lambda _:None),rows)
        self.assertEqual(calls,[True])

    def test_auto_detector_returns_no_slides_for_webcam_only_video(self):
        video=self.base/'webcam_only.mp4'
        subprocess.run([core.ffmpeg(),'-hide_banner','-loglevel','error','-y','-f','lavfi','-i',"color=c=0x465565:s=640x360:r=5:d=5,drawbox=x='100+20*t':y=90:w=140:h=180:color=0xC69A7B:t=fill",'-an','-c:v','libx264','-threads','2',str(video)],check=True)
        out=self.base/self._testMethodName;out.mkdir()
        stop=threading.Event();meta=core.source_info(video,stop)
        rows=core.extract_slides(video,out,core.Options(auto_detect=True,transcript=False,audio=False),meta['duration'],stop,lambda *_:None,lambda _:None,meta)
        self.assertEqual(rows,[])
        self.assertTrue(core.valid(out/'slides.pdf'))
        self.assertIn(b'/Count 0',(out/'slides.pdf').read_bytes())
        with (out/'slides.csv').open(encoding='utf-8-sig') as f:self.assertEqual(len(list(csv.reader(f,delimiter=';'))),1)
    def test_motion_aware_extractor_and_manual_mode(self):
        np=__import__('numpy')
        font_path=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'arial.ttf' if os.name=='nt' else Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
        font=ImageFont.truetype(str(font_path),16) if font_path.is_file() else ImageFont.load_default()
        for side in ('left','right'):
            def frame_at(position):
                image=Image.new('RGB',(640,360),(35,42,52));draw=ImageDraw.Draw(image)
                x=0 if side=='left' else 320
                draw.rectangle((x,0,x+319,359),fill=(242,242,236))
                marker_x=8 if side=='left' else 630
                other_x=630 if side=='left' else 8
                draw.rectangle((marker_x,8,marker_x+5,350),fill=(0,255,0))
                draw.rectangle((other_x,8,other_x+5,350),fill=(255,0,0))
                draw.text((x+18,22),'LECTURE: FISH BIOLOGY',font=font,fill=(15,25,35))
                for j,y in enumerate((82,132,182,232,282)):
                    draw.text((x+22,y),f'{j+1}. Salmo salar and aquaculture',font=font,fill=(15,25,35))
                cx=position if side=='left' else position-220
                draw.ellipse((cx-35,105,cx+35,175),fill=(190,145,115))
                return np.array(image)
            previous=frame_at(430 if side=='left' else 430)
            current=frame_at(465 if side=='left' else 395)
            result=slide_detection.extract_region(current,(0.,0.,1.,1.),None,previous)
            self.assertIsNotNone(result,side)
            image,roi,confidence,source=result
            self.assertEqual(source,'automatic')
            if side=='left':self.assertLess(roi[2],.75)
            else:self.assertGreater(roi[0],.25)
        blank=Image.new('RGB',(640,360),(70,85,95));draw=ImageDraw.Draw(blank)
        draw.ellipse((230,35,410,215),fill=(190,145,115))
        prev=np.array(blank);draw.ellipse((250,35,430,215),fill=(190,145,115))
        self.assertIsNone(slide_detection.extract_region(np.array(blank),(0.,0.,1.,1.),None,prev))
        manual=slide_detection.extract_region(np.zeros((360,640,3),dtype='uint8'),(.1,.2,.8,.9))
        self.assertEqual(manual[3],'manual');self.assertEqual(manual[1],(.1,.2,.8,.9))
    def test_region_resume_smoothing_restores_metrics(self):
        previous=core.restore_region_record({'crop':[0.,0.,.5,1.],'score':.70,'motion':.01,'text_chars':68,'text_words':10})
        current={'crop':(.01,0.,.51,1.),'score':.65,'motion':.02,'characters':50,'words':8}
        result=slide_detection.smooth_region(previous,current)
        self.assertIs(result,previous)
        self.assertEqual(result['characters'],68);self.assertEqual(result['words'],10);self.assertEqual(result['motion'],.01)
    def test_ocr_evidence_rejects_real_kontur_chat_panel(self):
        chat="""Контур Tonk
Гистология и эмбриология рыб
Чат
Общий Вопросы Личные
Сегодня
Райков Георгий Олегович
13:00
день добрый
13:01
Райков Георгий Олегович
Через пару минут еще двое подойдут
Павел Никишин
13:02
добрый день!
Отправить сообщение"""
        evidence=slide_detection.ocr_evidence(chat)
        self.assertFalse(evidence['eligible'])
        self.assertTrue(evidence['interface_only'])
        slide="""Строение эукариотической клетки
Поверхностный аппарат
Оболочка
Наружная клеточная мембрана
Цитоплазма
Органоиды
Включения
Ядро"""
        self.assertTrue(slide_detection.ocr_evidence(slide)['eligible'])
        mixed="""Контур Tonk
Чат
Общий Вопросы Личные
Отправить сообщение
Вопрос 1
Есть межклеточное вещество?
Нет
Да"""
        self.assertFalse(slide_detection.ocr_evidence(mixed)['eligible'])
        single_marker_chat="""Контур Tonk
Гистология и эмбриология рыб
Чат
Общий Вопросы Личные
Сегодня
Райков Георгий Олегович
13:01
день добрый"""
        self.assertFalse(slide_detection.ocr_evidence(single_marker_chat)['eligible'])
        repeated_chat="""Райков Георгий Олегович
Ермолина Софья
Райков Георгий Олегович
Павлюж Диана
Райков Георгий Олегович
Ермолина Софья
Павлюж Диана
Райков Георгий Олегович
Ермолина Софья"""
        self.assertFalse(slide_detection.ocr_evidence(repeated_chat)['eligible'])
        overlay="""NVIDIA Галерея
Мгновенный повтор
Вы покинули встречу
Снимок экрана
Создайте своё пространство
Остановить и сохранить"""
        self.assertFalse(slide_detection.ocr_evidence(overlay)['eligible'])

    def test_detector_prefers_slide_over_left_chat_panel(self):
        np=__import__('numpy')
        frames=[]
        for _ in range(5):
            image=Image.new('RGB',(640,360),(28,32,40));draw=ImageDraw.Draw(image)
            draw.rectangle((0,0,220,359),fill=(65,72,82))
            draw.rectangle((215,5,219,355),fill=(255,0,0))
            for y in range(22,340,28):
                draw.text((12,y),'Chat user 13:02',fill=(225,230,235))
            draw.rectangle((270,42,630,326),fill=(248,248,242),outline=(10,15,20),width=4)
            draw.rectangle((624,48,628,320),fill=(0,255,0))
            draw.text((292,62),'LECTURE: FISH BIOLOGY',fill=(10,15,20))
            for j,y in enumerate((112,158,204,250,290)):
                draw.text((292,y),f'{j+1}. Salmo salar and aquaculture',fill=(10,15,20))
            frames.append(np.array(image))
        def ocr(crops):
            out=[]
            for crop in crops:
                green=((crop[:,:,1]>220)&(crop[:,:,0]<40)&(crop[:,:,2]<40)).any()
                red=((crop[:,:,0]>220)&(crop[:,:,1]<40)&(crop[:,:,2]<40)).any()
                white=float((crop[:,:,0]>190).mean())
                if green and not red and white>.30:
                    out.append('LECTURE FISH BIOLOGY\nSalmo salar and aquaculture\nGrowth and reproduction\nScientific terminology and cell structure')
                elif white>.16:
                    out.append('Контур Tonk\nЧат\nОбщий Вопросы Личные\nОтправить сообщение\nВопрос 1\nЕсть межклеточное вещество?')
                else:
                    out.append('Контур Tonk\nЧат\nОбщий Вопросы Личные\nСегодня\nОтправить сообщение')
            return out
        found=slide_detection.choose_region(frames,ocr)
        self.assertIsNotNone(found)
        x1,y1,x2,y2=found['crop']
        self.assertGreaterEqual(x1,.20)
        self.assertGreater(x2,.90)
        self.assertGreaterEqual(found['score'],slide_detection.MIN_SCORE)
    def test_kontur_layout_selects_shared_slide_not_chat_or_webcam(self):
        np=__import__('numpy')
        font_path=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'arial.ttf' if os.name=='nt' else Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
        font=ImageFont.truetype(str(font_path),22) if font_path.is_file() else ImageFont.load_default()
        frames=[]
        for _ in range(5):
            image=Image.new('RGB',(960,540),(25,29,37));draw=ImageDraw.Draw(image)
            draw.rectangle((0,0,960,38),fill=(42,45,52))
            draw.rectangle((0,38,148,520),fill=(52,56,64))
            draw.rectangle((830,38,959,520),fill=(35,38,45))
            draw.rectangle((78,250,88,260),fill=(255,0,0))
            draw.rectangle((888,250,898,260),fill=(0,0,255))
            draw.rectangle((160,58,820,505),fill=(12,14,18))
            draw.rectangle((170,82,810,485),fill=(248,248,242),outline=(5,8,12),width=4)
            draw.rectangle((780,90,788,470),fill=(0,255,0))
            draw.text((205,105),'LECTURE: FISH HISTOLOGY',font=font,fill=(12,18,24))
            for j,y in enumerate((170,220,270,320,370,420)):
                draw.text((205,y),f'{j+1}. Scientific lecture content and aquaculture',font=font,fill=(12,18,24))
            frames.append(np.array(image))
        def ocr(crops):
            out=[]
            for crop in crops:
                red=((crop[:,:,0]>220)&(crop[:,:,1]<40)&(crop[:,:,2]<40)).any()
                green=((crop[:,:,1]>220)&(crop[:,:,0]<40)&(crop[:,:,2]<40)).any()
                blue=((crop[:,:,2]>220)&(crop[:,:,0]<40)&(crop[:,:,1]<40)).any()
                if green and not red and not blue:
                    out.append('LECTURE FISH HISTOLOGY\nScientific lecture content and aquaculture\nFish tissues and cell structure\nMorphology and physiology\nScientific terminology')
                elif red or blue:
                    out.append('Контур Tonk\nЧат\nОбщий Вопросы Личные\nУчастники\nРайков Георгий Олегович\n13:01\nОтправить сообщение')
                else:
                    out.append('')
            return out
        found=slide_detection.choose_region(frames,ocr)
        self.assertIsNotNone(found)
        x1,y1,x2,y2=found['crop']
        self.assertGreaterEqual(x1,.12)
        self.assertLessEqual(x1,.22)
        self.assertGreaterEqual(x2,.78)
        self.assertLessEqual(x2,.88)
        self.assertEqual(found['strong_ui'],0)
        webcam=[]
        for i in range(5):
            image=Image.new('RGB',(960,540),(25,29,37));draw=ImageDraw.Draw(image)
            draw.rectangle((0,0,960,38),fill=(42,45,52))
            draw.rectangle((0,38,148,520),fill=(52,56,64))
            draw.rectangle((830,38,959,520),fill=(35,38,45))
            draw.rectangle((78,250,88,260),fill=(255,0,0))
            draw.rectangle((888,250,898,260),fill=(0,0,255))
            draw.rectangle((160,58,820,505),fill=(15,35,55))
            draw.ellipse((360+i*3,150,600+i*3,410),fill=(45,95,145))
            webcam.append(np.array(image))
        self.assertIsNone(slide_detection.choose_region(webcam,ocr))

    def test_fullscreen_slide_keeps_full_slide_bounds(self):
        np=__import__('numpy')
        font_path=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'arial.ttf' if os.name=='nt' else Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
        font=ImageFont.truetype(str(font_path),18) if font_path.is_file() else ImageFont.load_default()
        frames=[]
        for _ in range(5):
            image=Image.new('RGB',(640,360),(248,248,244));draw=ImageDraw.Draw(image)
            draw.text((24,20),'LECTURE: FISH BIOLOGY',font=font,fill=(10,15,20))
            for j,y in enumerate((72,116,160,204,248,292)):
                draw.text((24,y),f'{j+1}. Salmo salar and aquaculture research',font=font,fill=(10,15,20))
            frames.append(np.array(image))
        def ocr(crops):
            out=[]
            for crop in crops:
                if crop.shape[1]>=560 and crop.shape[0]>=310:
                    out.append('LECTURE FISH BIOLOGY\nSalmo salar and aquaculture research\nOncorhynchus mykiss\nAquaculture and fish reproduction\nScientific terminology and cell biology')
                else:
                    out.append('LECTURE FISH BIOLOGY\nSalmo salar and aquaculture')
            return out
        found=slide_detection.choose_region(frames,ocr)
        self.assertIsNotNone(found)
        x1,y1,x2,y2=found['crop']
        self.assertGreaterEqual((x2-x1)*(y2-y1),.80)
    def test_temporal_ocr_detector_finds_centered_presentation_window(self):
        np=__import__('numpy')
        frames=[]
        for _ in range(5):
            image=Image.new('RGB',(640,360),(38,43,52));draw=ImageDraw.Draw(image)
            draw.rectangle((150,70,490,290),fill=(244,244,238),outline=(15,20,25),width=4)
            draw.rectangle((484,74,488,286),fill=(0,255,0))
            draw.rectangle((4,4,8,350),fill=(255,0,0))
            draw.rectangle((632,4,636,350),fill=(255,0,0))
            draw.text((175,88),'LECTURE: FISH BIOLOGY',fill=(10,15,20))
            for j,y in enumerate((125,160,195,230,260)):
                draw.text((175,y),f'{j+1}. Salmo salar and aquaculture',fill=(10,15,20))
            frames.append(np.array(image))
        def ocr(crops):
            out=[]
            for crop in crops:
                green=((crop[:,:,1]>220)&(crop[:,:,0]<40)&(crop[:,:,2]<40)).any()
                red=((crop[:,:,0]>220)&(crop[:,:,1]<40)&(crop[:,:,2]<40)).any()
                white=float((crop[:,:,0]>180).mean())
                out.append('LECTURE FISH BIOLOGY\nSalmo salar and aquaculture\nGrowth reproduction genetics' if green and not red and .42<=white<=.97 else '')
            return out
        found=slide_detection.choose_region(frames,ocr)
        self.assertIsNotNone(found)
        x1,y1,x2,y2=found['crop']
        area=(x2-x1)*(y2-y1)
        self.assertGreater(x1,.02);self.assertLess(x2,.98)
        self.assertGreater(y1,.02);self.assertLess(y2,.98)
        self.assertGreaterEqual(area,slide_detection.MIN_AREA)
        self.assertLess(area,.88)
    def test_temporal_ocr_detector_tracks_moving_layout(self):
        np=__import__('numpy')
        font_path=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'arial.ttf' if os.name=='nt' else Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
        font=ImageFont.truetype(str(font_path),16) if font_path.is_file() else ImageFont.load_default()
        for side in ('left','right'):
            frames=[]
            for i in range(5):
                image=Image.new('RGB',(640,360),(35,42,52));draw=ImageDraw.Draw(image)
                x=0 if side=='left' else 320
                draw.rectangle((x,0,x+319,359),fill=(242,242,236))
                marker_x=8 if side=='left' else 630
                other_x=630 if side=='left' else 8
                draw.rectangle((marker_x,8,marker_x+5,350),fill=(0,255,0))
                draw.rectangle((other_x,8,other_x+5,350),fill=(255,0,0))
                draw.text((x+18,22),'LECTURE: FISH BIOLOGY',font=font,fill=(15,25,35))
                for j,y in enumerate((82,132,182,232,282)):
                    draw.text((x+22,y),f'{j+1}. Salmo salar and aquaculture',font=font,fill=(15,25,35))
                # Simulate a moving webcam speaker on the opposite side.
                cx=(430+i*9) if side=='left' else (210-i*9)
                draw.ellipse((cx-35,105,cx+35,175),fill=(190,145,115))
                frames.append(np.array(image))
            def ocr(crops):
                out=[]
                for crop in crops:
                    green=((crop[:,:,1]>220)&(crop[:,:,0]<40)&(crop[:,:,2]<40)).any()
                    red=((crop[:,:,0]>220)&(crop[:,:,1]<40)&(crop[:,:,2]<40)).any()
                    out.append('Salmo salar and aquaculture\nFish biology and scientific terminology\nGrowth and reproduction' if green and not red else '')
                return out
            found=slide_detection.choose_region(frames,ocr)
            self.assertIsNotNone(found,side)
            x1,y1,x2,y2=found['crop']
            if side=='left':self.assertLess(x1,.2);self.assertLess(x2,.75)
            else:self.assertGreater(x1,.25);self.assertGreater(x2,.78)
            self.assertGreaterEqual(found['score'],slide_detection.MIN_SCORE)
            x1,y1,x2,y2=found['crop'];self.assertGreaterEqual((x2-x1)*(y2-y1),slide_detection.MIN_AREA)
        blank=[]
        for i in range(5):
            image=Image.new('RGB',(640,360),(70,85,95));draw=ImageDraw.Draw(image)
            draw.ellipse((210+i*12,35,390+i*12,215),fill=(190,145,115))
            blank.append(np.array(image))
        self.assertIsNone(slide_detection.choose_region(blank,lambda crops:['']*len(crops)))
        self.assertIsNone(slide_detection.choose_region(blank,lambda crops:['Mute Camera\nParticipants Chat']*len(crops)))
    def test_ai_export_exact_materials(self):
        root=self.base/'export_fixture';root.mkdir()
        folder=root/'lecture_1';folder.mkdir();(folder/'slides').mkdir()
        for name,data in [('slides.pdf',b'%PDF-test'),('slides.csv',b'slide;seconds'),('regions.json',b'{\"regions\":[]}'),('lecture.srt',b'1'),('lecture.txt',b'text'),('slide_text.json',b'{}'),('audio.mp3',b'audio'),('job.json',b'{}'),('processing.log',b'log')]:
            (folder/name).write_bytes(data)
        (folder/'slides'/'001.jpg').write_bytes(b'jpg')
        other=root/'unrelated';other.mkdir();(other/'lecture.txt').write_text('other')
        records=[{'source':str(self.video),'output':str(folder),'status':'Готово'}]
        target=root/'lecture.zip'
        ai_export.export_zip(records,target,threading.Event())
        with zipfile.ZipFile(target) as z:
            self.assertIsNone(z.testzip())
            manifest=json.loads(z.read('manifest.json'))
            self.assertEqual(len(manifest['lectures']),1)
            entry=manifest['lectures'][0];self.assertFalse(entry['partial'])
            self.assertEqual(set(entry['files']),{'slides.pdf','slides.csv','regions.json','lecture.srt','lecture.txt','slide_text.json'})
            self.assertEqual(entry['source'],self.video.name)
            self.assertFalse(any('audio.mp3' in n or 'unrelated' in n or 'job.json' in n or n.endswith('.jpg') for n in z.namelist()))
    def test_ai_export_partial_batch_and_cancel(self):
        root=self.base/'export_partial';root.mkdir()
        first=root/'one';first.mkdir();(first/'slides').mkdir()
        (first/'slides'/'001.jpg').write_bytes(b'jpeg')
        (first/'lecture.partial.srt').write_bytes(b'partial')
        second=root/'two';second.mkdir();(second/'lecture.txt').write_bytes(b'complete')
        records=[{'source':'first.mp4','output':str(first),'status':'Остановлено','test':True},{'source':'second.mp4','output':str(second),'status':'Готово'},{'source':'pending.mp4','output':None,'status':'Ожидает'}]
        target=root/'batch.zip'
        ai_export.export_zip(records,target,threading.Event())
        with zipfile.ZipFile(target) as z:
            entries=json.loads(z.read('manifest.json'))['lectures']
            self.assertEqual(len(entries),2);self.assertTrue(entries[0]['partial']);self.assertTrue(entries[0]['test'])
            self.assertIn('slides/001.jpg',entries[0]['files'])
        previous=target.read_bytes();stop=threading.Event()
        with self.assertRaises(core.Cancelled):
            ai_export.export_zip(records,target,stop,lambda *_:stop.set())
        self.assertEqual(target.read_bytes(),previous)
        self.assertFalse(list(root.glob('lecture-export-*.tmp')))
    def test_batch_failure_and_resume(self):
        root=self.base/'batch_failure'
        bad=self.base/'batch_bad.mp4';bad.write_bytes(b'not a movie')
        missing=self.base/'batch_missing.mp4'
        opt=core.Options(transcript=False,auto_detect=False)
        jobs=[(self.video,opt),(bad,opt),(missing,opt),(self.video,opt)]
        out,status,errors=batch.run_batch(jobs,root,threading.Event(),lambda *_:None,lambda _:None)
        report=core.read_json(next(root.glob('queue_*.json')))
        self.assertEqual([r['status'] for r in report],['Готово','Завершено с ошибками','Ошибка','Готово'])
        self.assertEqual(report[0]['output'],report[3]['output'])
        self.assertTrue(core.valid(Path(report[0]['output'])/'slides.pdf'))
        self.assertIn('готово 2/4',status);self.assertIn('ошибок 2',status)
        self.assertTrue(errors)
    def test_batch_stop_preserves_pending(self):
        stop=threading.Event();calls=[]
        def runner(path,dest,opt,event,progress,log):
            calls.append(path);event.set()
            return dest/'partial','Остановлено',[]
        root=self.base/'batch_stop'
        jobs=[(self.video,core.Options()),(self.noaudio,core.Options())]
        _,status,errors=batch.run_batch(jobs,root,stop,lambda *_:None,lambda _:None,runner=runner)
        report=core.read_json(next(root.glob('queue_*.json')))
        self.assertEqual(len(calls),1)
        self.assertEqual([r['status'] for r in report],['Остановлено','Ожидает'])
        self.assertIn('осталось 2',status)
    def test_normal_and_resume(self):
        out,s,e=self.run_job();self.assertEqual(s,'Готово',e)
        with (out/'slides.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f,delimiter=';'))
        self.assertEqual([float(r['seconds']) for r in rows],[0.,5.,10.]);self.assertTrue((out/'slides.pdf').read_bytes().startswith(b'%PDF'));self.assertTrue(core.valid(out/'audio.mp3'))
        with patch.object(core,'extract_slides',side_effect=AssertionError('should skip')),patch.object(core,'extract_audio',side_effect=AssertionError('should skip')):
            o,s,e=self.run_job();self.assertEqual(o,out);self.assertEqual(s,'Готово',e)
    def test_cancel_slide_resume(self):
        stop=threading.Event()
        def log(s):
            if 'Слайд 001' in s:stop.set()
        out,s,e=self.run_job(stop=stop,log=log);self.assertEqual(s,'Остановлено');self.assertTrue((out/'slide_state.json').exists())
        o,s,e=self.run_job();self.assertEqual(o,out);self.assertEqual(s,'Готово',e);self.assertEqual(len(list((o/'slides').glob('*.jpg'))),3)
    def test_pdf_failure_resume(self):
        with patch.object(core,'slide_pdf',side_effect=OSError('simulated PDF failure')):out,s,e=self.run_job()
        self.assertEqual(s,'Завершено с ошибками');self.assertTrue((out/'audio.mp3').exists());self.assertTrue(core.read_json(out/'slide_state.json')['done'])
        o,s,e=self.run_job();self.assertEqual(o,out);self.assertEqual(s,'Готово',e);self.assertTrue((o/'slides.pdf').exists())
    def test_no_audio(self):
        out,s,e=self.run_job(video=self.noaudio,opt=core.Options());self.assertEqual(s,'Завершено с ошибками');self.assertTrue((out/'slides.pdf').exists());self.assertFalse((out/'audio.mp3').exists());self.assertIn('аудиодорожки',' '.join(e))
    def test_broken_file(self):
        bad=self.base/'broken.mp4';bad.write_bytes(b'not video');out,s,e=self.run_job(video=bad);self.assertEqual(s,'Завершено с ошибками');self.assertTrue(e)
    def test_empty_file(self):
        bad=self.base/'empty.mp4';bad.touch()
        with self.assertRaises(ValueError):self.run_job(video=bad)
    def test_low_space(self):
        with patch.object(core.shutil,'disk_usage',return_value=types.SimpleNamespace(free=1024)):
            with self.assertRaisesRegex(OSError,'Недостаточно места'):self.run_job()
    def test_lock(self):
        p=self.base/'test.lock'
        with core.lock(p):
            with self.assertRaises(RuntimeError):
                with core.lock(p):pass
        with core.lock(p):pass
    def test_watchdog_cancel(self):
        stop=threading.Event();timer=threading.Timer(.3,stop.set);timer.start();t=time.monotonic()
        try:
            with self.assertRaises(core.Cancelled):
                with core.watched([sys.executable,'-c','import time;time.sleep(30)'],stop) as (p,tick,verify,err):p.stdout.read(1);verify()
            self.assertLess(time.monotonic()-t,5)
        finally:timer.cancel()
    def test_whisper_pcm_samples(self):
        p=self.base/'pcm.wav'
        with wave.open(str(p),'wb') as wf:
            wf.setparams((1,2,16000,0,'NONE','not compressed'))
            wf.writeframes(struct.pack('<hhh',-32768,0,32767))
        samples=core.whisper_samples(p)
        self.assertEqual(samples.dtype,core.np.float32)
        self.assertEqual(samples.tolist(),[-1.,0.,32767/32768])
    def test_whisper_pcm_rejects_wrong_format(self):
        p=self.base/'wrong-pcm.wav'
        with wave.open(str(p),'wb') as wf:
            wf.setparams((2,2,44100,0,'NONE','not compressed'))
            wf.writeframes(b'\x00'*8)
        with self.assertRaises(ValueError):core.whisper_samples(p)
    def test_vad_retry_for_non_silent_audio(self):
        calls=[];logs=[]
        class Model:
            def transcribe(self,samples,**kwargs):
                calls.append(kwargs['vad_filter'])
                return iter([] if kwargs['vad_filter'] else [types.SimpleNamespace(text='Рыбы')]),None
        result=list(core.recognize_segments(Model(),core.np.full(16000,.02,dtype=core.np.float32),'ru',threading.Event(),logs.append))
        self.assertEqual(calls,[True,False]);self.assertEqual(result[0].text,'Рыбы');self.assertTrue(logs)
    def test_vad_no_retry_for_silence(self):
        calls=[]
        class Model:
            def transcribe(self,samples,**kwargs):
                calls.append(kwargs['vad_filter']);return iter([]),None
        result=list(core.recognize_segments(Model(),core.np.zeros(16000,dtype=core.np.float32),'ru',threading.Event(),lambda _:None))
        self.assertEqual(calls,[True]);self.assertEqual(result,[])
    def test_word_timestamps_split_pause(self):
        W=types.SimpleNamespace
        seg=W(start=1.,end=24.,text='Рыбы живут в воде.',words=[
            W(start=1.,end=1.5,word=' Рыбы'),W(start=1.5,end=2.,word=' живут'),
            W(start=22.,end=22.2,word=' в'),W(start=22.2,end=23.,word=' воде.')])
        self.assertEqual(core.segment_rows(seg,0,0,60,60),[[1.,2.,'Рыбы живут'],[22.,23.,'в воде.']])
    def test_word_timestamps_chunk_ownership(self):
        W=types.SimpleNamespace
        seg=W(start=0.,end=4.,text='Рыбы живут в воде.',words=[
            W(start=0.,end=1.,word=' Рыбы'),W(start=1.,end=2.,word=' живут'),
            W(start=2.,end=3.,word=' в'),W(start=3.,end=4.,word=' воде.')])
        self.assertEqual(core.segment_rows(seg,598,0,600,1200),[[598.,600.,'Рыбы живут']])
        self.assertEqual(core.segment_rows(seg,598,600,1200,1200),[[600.,602.,'в воде.']])
    def test_auto_glossary_switches_with_slides(self):
        catalog=glossary.load_glossary()
        slides=[(0,'Salmo salar Oncorhynchus mykiss'),(600,'нитрификация нитрит аммонификация')]
        first=glossary.terms_for_window(catalog,('Мой термин',),'',slides,0,600)
        second=glossary.terms_for_window(catalog,('Мой термин',),'',slides,600,1200)
        self.assertEqual(first[0],'Мой термин')
        self.assertIn('Salmo salar',first)
        self.assertNotIn('нитрификация',first)
        self.assertIn('нитрификация',second)
        self.assertNotIn('Salmo salar',second)
    def test_auto_glossary_no_ocr_fallback(self):
        out,s,e=self.run_job()
        with patch.object(core,'ocr_engine',return_value=(None,None)):
            self.assertEqual(core.automatic_glossary(out,core.Options(),threading.Event(),lambda *_:None,lambda _:None),[])
        opt=core.Options(auto_glossary=True,title='Нитрификация в УЗВ',terms=('Личный термин',))
        plan=core.glossary_plan(out,opt,1200,threading.Event(),lambda _:None)
        self.assertEqual(len(plan),2);self.assertIn('нитрификация',plan[0]);self.assertEqual(plan[0][0],'Личный термин')
        with patch.object(core,'load_glossary',side_effect=AssertionError('cached plan')):
            self.assertEqual(core.glossary_plan(out,opt,1200,threading.Event(),lambda _:None),plan)
    def test_auto_glossary_ocr_resume(self):
        out,s,e=self.run_job()
        stop=threading.Event();calls=[]
        def ocr(exe,langs,path,stop):
            calls.append(path.name)
            if len(calls)==2:raise core.Cancelled()
            return 'Salmo salar'
        with patch.object(core,'ocr_engine',return_value=('mock','rus+eng')),patch.object(core,'slide_ocr',side_effect=ocr):
            with self.assertRaises(core.Cancelled):core.automatic_glossary(out,core.Options(),stop,lambda *_:None,lambda _:None)
        first=calls[0]
        with patch.object(core,'ocr_engine',return_value=('mock','rus+eng')),patch.object(core,'slide_ocr',return_value='нитрификация') as mock:
            result=core.automatic_glossary(out,core.Options(),stop,lambda *_:None,lambda _:None)
        self.assertEqual(mock.call_count,2);self.assertEqual(result[0]['file'],first);self.assertEqual(result[0]['text'],'Salmo salar')
        self.assertEqual(result[1]['text'],'нитрификация')
        with patch.object(core,'slide_ocr',side_effect=AssertionError('cached OCR')):
            self.assertEqual(core.automatic_glossary(out,core.Options(),stop,lambda *_:None,lambda _:None),result)
    def test_glossary_catalogue(self):
        data=glossary.load_glossary()
        self.assertGreaterEqual(len(data),11)
        self.assertGreaterEqual(len({x.casefold() for terms in data.values() for x in terms}),1500)
        self.assertIn('Salmo salar',data['Систематика рыб и латинские названия'])
        self.assertIn('УЗВ',data['Рыбоводство и аквакультура'])
    def test_glossary_selection_and_dedup(self):
        terms=glossary.select_terms('Систематика рыб и латинские названия','Salmo salar, salmo salar; Мой термин','Oncorhynchus mykiss')
        self.assertEqual(terms[:3],('Salmo salar','Мой термин','Oncorhynchus mykiss'))
        self.assertEqual(glossary.select_terms(glossary.OFF),())
        self.assertEqual(glossary.select_terms(glossary.OFF,'Мой термин'),('Мой термин',))
        self.assertLessEqual(sum(len(x)+2 for x in terms),glossary.MAX_CANDIDATES_CHARS)
    def test_glossary_token_limits_and_forwarding(self):
        class Tokenizer:
            def encode(self,s,**kwargs):return types.SimpleNamespace(ids=list(s))
        class Model:
            hf_tokenizer=Tokenizer()
            def transcribe(self,samples,**kwargs):
                calls.append(kwargs)
                return iter([types.SimpleNamespace(text='Рыбы')]),None
        calls=[];model=Model()
        hints=glossary.whisper_hints(model,['Salmo salar']+['term'+str(i) for i in range(100)],'Лекция по биологии рыб '+('слово '*30))
        self.assertTrue(hints['hotwords'].startswith('Salmo salar'))
        self.assertLessEqual(len(' '+hints['hotwords']),96)
        self.assertLessEqual(len(' '+hints['initial_prompt']),32)
        list(core.recognize_segments(model,core.np.ones(16000,dtype=core.np.float32),'ru',threading.Event(),lambda _:None,hints))
        self.assertEqual(calls[0]['hotwords'],hints['hotwords'])
        self.assertEqual(calls[0]['initial_prompt'],hints['initial_prompt'])
    def test_glossary_custom_input_limit(self):
        with self.assertRaises(ValueError):glossary.custom_terms('x'*(glossary.MAX_CUSTOM_CHARS+1))
    def test_transcript_resume_and_fallback(self):
        calls=[];fail=[True]
        class Model:
            def __init__(self,*args,device='cpu',**kwargs):
                if device=='cuda':raise RuntimeError('simulated CUDA error')
            def transcribe(self,wav,**kwargs):
                calls.append(len(wav))
                assert isinstance(wav,core.np.ndarray) and wav.dtype==core.np.float32 and wav.ndim==1
                assert core.np.max(core.np.abs(wav))<=1.0
                if fail[0] and len(calls)==2:raise RuntimeError('simulated model failure')
                d=len(wav)/16000
                return iter([types.SimpleNamespace(start=.5,end=min(3.5,d),text='Тест')] if d>.5 else []),types.SimpleNamespace(language='ru')
        fake=types.SimpleNamespace(WhisperModel=Model);opt=core.Options(slides=False,transcript=True,device='cuda')
        with patch.dict(sys.modules,{'faster_whisper':fake}),patch.object(core,'CHUNK',5),patch.object(core,'OVERLAP',0):
            out,s,e=self.run_job(opt=opt);self.assertEqual(s,'Завершено с ошибками');self.assertEqual(len(list((out/'transcript_chunks').glob('*.json'))),1);self.assertTrue((out/'lecture.partial.srt').exists());self.assertTrue((out/'audio.mp3').exists())
            fail[0]=False;before=len(calls);o,s,e=self.run_job(opt=opt);self.assertEqual(o,out);self.assertEqual(s,'Готово',e);self.assertEqual(len(calls)-before,__import__('math').ceil(core.audio_duration(out/'audio.mp3',threading.Event())/5)-1);self.assertIn('00:00:10,500', (out/'lecture.srt').read_text());self.assertFalse((out/'lecture.partial.srt').exists())
    def test_isolated_whisper(self):
        stub=self.base/self._testMethodName;stub.mkdir()
        (stub/'faster_whisper.py').write_text("from types import SimpleNamespace as S\nclass WhisperModel:\n def __init__(self,*a,**k):pass\n def transcribe(self,*a,**k):return iter([S(start=1.,end=2.,text='mock child')]),S(language='ru')\n",encoding='utf-8')
        with patch.dict(os.environ,{'PYTHONPATH':str(stub)+os.pathsep+os.environ.get('PYTHONPATH','')}):
            o,s,e=core.process(self.video,stub/'out',core.Options(slides=False),threading.Event(),lambda *_:None,lambda _:None)
        self.assertEqual(s,'Готово',e);self.assertIn('mock child',(o/'lecture.srt').read_text())
    def test_isolated_whisper_cancel(self):
        stub=self.base/self._testMethodName;stub.mkdir()
        (stub/'faster_whisper.py').write_text("import time\nclass WhisperModel:\n def __init__(self,*a,**k):time.sleep(60)\n",encoding='utf-8')
        stop=threading.Event()
        def log(s):
            if s.startswith('Whisper:'):stop.set()
        with patch.dict(os.environ,{'PYTHONPATH':str(stub)+os.pathsep+os.environ.get('PYTHONPATH','')}):
            o,s,e=core.process(self.video,stub/'out',core.Options(slides=False),stop,lambda *_:None,log)
        self.assertEqual(s,'Остановлено');self.assertTrue((o/'audio.mp3').exists());self.assertFalse((o/'lecture.srt').exists())
    def test_quick_test(self):
        o,s,e=core.quick_test(self.video,self.base/self._testMethodName,core.Options(transcript=False),threading.Event(),lambda *_:None,lambda _:None);self.assertEqual(s,'Готово',e);self.assertTrue((o/'slides.pdf').exists())
    def test_many_slides(self):
        root=self.base/self._testMethodName;root.mkdir();p=root/'slide.jpg';Image.new('RGB',(1920,1080),'gray').save(p,quality=94)
        core.slide_pdf([(i*10,p) for i in range(350)],root/'large.pdf');self.assertTrue(core.valid(root/'large.pdf'))
        # Check PDF xref and page tree (independent PDF render is done in packaging QA).
        data=(root/'large.pdf').read_bytes();self.assertIn(b'/Count 350',data);self.assertIn(b'%%EOF',data)

if __name__=='__main__':unittest.main(verbosity=2)
