"""Conservative adaptive presentation-region detection.

The detector scores candidate rectangles using temporal stability, edge density,
area and actual OCR text. It deliberately returns None when there is not enough
evidence, rather than treating a webcam frame as a slide.
"""
from __future__ import annotations
import re
import cv2
import numpy as np

GRID_COLS=24
GRID_ROWS=18
SMALL_SIZE=(480,270)
MIN_AREA=.16
MIN_CHARS=22
MIN_WORDS=4
MIN_LINES=2
MIN_SCORE=.54

def _rect_mean(integral,x1,y1,x2,y2):
    area=(x2-x1)*(y2-y1)
    return float((integral[y2,x2]-integral[y1,x2]-integral[y2,x1]+integral[y1,x1])/area)

def _iou(a,b):
    x1=max(a[0],b[0]);y1=max(a[1],b[1]);x2=min(a[2],b[2]);y2=min(a[3],b[3])
    inter=max(0.,x2-x1)*max(0.,y2-y1)
    aa=max(0.,a[2]-a[0])*max(0.,a[3]-a[1])
    bb=max(0.,b[2]-b[0])*max(0.,b[3]-b[1])
    return inter/max(1e-9,aa+bb-inter)

def choose_region(frames,ocr_text):
    """Return a normalized crop and evidence, or None when no slide is found."""
    if len(frames)<3:return None
    small=[cv2.resize(f,SMALL_SIZE,interpolation=cv2.INTER_AREA) for f in frames]
    gray=[cv2.cvtColor(f,cv2.COLOR_RGB2GRAY) for f in small]
    motion=np.zeros((SMALL_SIZE[1],SMALL_SIZE[0]),dtype=np.float32)
    for a,b in zip(gray,gray[1:]):
        motion+=(cv2.absdiff(a,b)>18).astype(np.float32)
    motion/=max(1,len(gray)-1)
    median=np.median(np.stack(gray),axis=0).astype(np.uint8)
    edges=cv2.Canny(median,50,150).astype(np.float32)/255.
    tile_w=SMALL_SIZE[0]//GRID_COLS
    tile_h=SMALL_SIZE[1]//GRID_ROWS
    m=motion.reshape(GRID_ROWS,tile_h,GRID_COLS,tile_w).mean(axis=(1,3))
    e=edges.reshape(GRID_ROWS,tile_h,GRID_COLS,tile_w).mean(axis=(1,3))
    mi=cv2.integral(m);ei=cv2.integral(e)
    candidates=[]
    for y1 in range(GRID_ROWS):
        for y2 in range(y1+5,GRID_ROWS+1):
            h=y2-y1
            for x1 in range(GRID_COLS):
                for x2 in range(x1+7,GRID_COLS+1):
                    w=x2-x1
                    area=w*h/(GRID_COLS*GRID_ROWS)
                    ratio=(w*tile_w)/(h*tile_h)
                    if area<MIN_AREA or not .65<=ratio<=2.5:continue
                    mv=_rect_mean(mi,x1,y1,x2,y2)
                    ed=_rect_mean(ei,x1,y1,x2,y2)
                    stability=1-min(mv/.20,1)
                    edge=min(ed/.13,1)
                    size=min(area/.85,1)
                    visual=.48*stability+.18*edge+.18*size+.16*(1-min(mv/.05,1))
                    if visual>=.32:candidates.append((visual,x1,y1,x2,y2,mv,ed))
    candidates.sort(reverse=True)
    selected=[]
    for c in candidates:
        box=(c[1],c[2],c[3],c[4])
        if all(_iou(box,(b[1],b[2],b[3],b[4]))<.68 for b in selected):
            selected.append(c)
            if len(selected)>=10:break
    # Always test the whole frame: a genuine full-screen presentation has no
    # external border for the grid search to discover.
    mandatory=(.0,.0,1.0,1.0)
    if not any(_iou(mandatory,(b[1]/GRID_COLS,b[2]/GRID_ROWS,b[3]/GRID_COLS,b[4]/GRID_ROWS))>.98 for b in selected):
        selected.append((0.,0,0,GRID_COLS,GRID_ROWS,0.,0.))
    frame=frames[len(frames)//2]
    height,width=frame.shape[:2]
    best=None;pending=[]
    for c in selected:
        _,x1,y1,x2,y2,mv,ed=c
        x0=round(x1/GRID_COLS*width);x3=round(x2/GRID_COLS*width)
        y0=round(y1/GRID_ROWS*height);y3=round(y2/GRID_ROWS*height)
        crop=frame[y0:y3,x0:x3]
        if crop.size==0:continue
        pending.append((c,crop,x0,y0,x3,y3))
    texts=ocr_text([item[1] for item in pending]) if pending else []
    for (c,crop,x0,y0,x3,y3),text in zip(pending,texts):
        _,x1,y1,x2,y2,mv,ed=c
        words=re.findall(r'[^\W_]{2,}',text,flags=re.UNICODE)
        chars=sum(ch.isalnum() for ch in text)
        lines=[line for line in text.splitlines() if len(re.findall(r'[^\W_]{2,}',line))>=2]
        if chars<MIN_CHARS or len(words)<MIN_WORDS or len(lines)<MIN_LINES:continue
        text_score=.65*min(chars/100,1)+.35*min(len(words)/14,1)
        stability=1-min(mv/.20,1)
        edge=min(ed/.13,1)
        area=((x2-x1)*(y2-y1))/(GRID_COLS*GRID_ROWS)
        size=min(area/.85,1)
        text_density=min(chars/max(1,area*160),1.)
        score=.35*stability+.12*edge+.18*text_score+.20*text_density+.15*size
        if best is None or score>best['score']:
            best={'crop':(x1/GRID_COLS,y1/GRID_ROWS,x2/GRID_COLS,y2/GRID_ROWS),
                  'score':float(score),'motion':float(mv),'edge':float(ed),
                  'characters':chars,'words':len(words),'lines':len(lines),'text_density':float(text_density)}
    if best is None or best['score']<MIN_SCORE:return None
    return best

def smooth_region(previous,current):
    """Keep the previous crop for small detector jitter, but accept layout changes."""
    if previous is None or current is None:return current
    if _iou(previous['crop'],current['crop'])>=.78:
        return previous if current['score']<previous['score']+.12 else current
    return current
