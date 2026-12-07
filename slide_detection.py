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
MIN_AREA=.24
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
                    # Prefer a bounded presentation window over the entire conference canvas.
                    # Full-screen slides remain a fallback, not the default winner.
                    visual=.48*stability+.18*edge+.06*size+.12*(1-area)+.16*(1-min(mv/.05,1))
                    if visual>=.32:candidates.append((visual,x1,y1,x2,y2,mv,ed))
    candidates.sort(reverse=True)
    selected=[]
    for c in candidates:
        box=(c[1],c[2],c[3],c[4])
        if all(_iou(box,(b[1],b[2],b[3],b[4]))<.68 for b in selected):
            selected.append(c)
            if len(selected)>=10:break
    # A shared presentation is often a floating window centered over a call.
    # The whole-frame stability score can otherwise hide it, so explicitly
    # reserve OCR slots for compact, center-aligned candidates.
    centered=[]
    for c in candidates:
        _,x1,y1,x2,y2,mv,ed=c
        area=(x2-x1)*(y2-y1)/(GRID_COLS*GRID_ROWS)
        cx=(x1+x2)/(2*GRID_COLS);cy=(y1+y2)/(2*GRID_ROWS)
        if MIN_AREA<=area<=.88 and abs(cx-.5)<=.18 and abs(cy-.5)<=.18:
            centered.append(c)
    centered.sort(key=lambda c:c[0]+.18*(1-(c[3]-c[1])*(c[4]-c[2])/(GRID_COLS*GRID_ROWS)),reverse=True)
    for c in centered:
        box=(c[1],c[2],c[3],c[4])
        if all(_iou(box,(b[1],b[2],b[3],b[4]))<.78 for b in selected):
            selected.append(c)
            if len(selected)>=16:break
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
        # Two short subtitle/control lines are weak evidence of a presentation.
        if len(lines)==2 and (chars<40 or len(words)<7):continue
        text_score=.65*min(chars/100,1)+.35*min(len(words)/14,1)
        stability=1-min(mv/.20,1)
        edge=min(ed/.13,1)
        area=((x2-x1)*(y2-y1))/(GRID_COLS*GRID_ROWS)
        size=min(area/.85,1)
        text_density=min(chars/max(1,area*160),1.)
        # Text density and OCR quality matter more than filling the whole frame.
        # This favors the actual shared window when it sits over a call UI.
        score=.35*stability+.12*edge+.18*text_score+.20*text_density+.02*size+.13*(1-area)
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


def _rect_iou(a,b):
    ax,ay,aw,ah=a;bx,by,bw,bh=b
    inter=max(0,min(ax+aw,bx+bw)-max(ax,bx))*max(0,min(ay+ah,by+bh)-max(ay,by))
    return inter/max(1,aw*ah+bw*bh-inter)

def _proposals(frame):
    h,w=frame.shape[:2];out=[(0,0,w,h)]
    for frac in (.42,.50,.58,.66,.74,.82):
        cw=max(1,int(w*frac))
        for x in (0,(w-cw)//2,w-cw):
            for yf,yf_h in ((0,.94),(.04,.92),(.12,.76)):
                y=int(h*yf);ch=max(1,int(h*yf_h));out.append((x,y,cw,min(ch,h-y)))
    small=cv2.resize(frame,(640,360),interpolation=cv2.INTER_AREA)
    gray=cv2.cvtColor(small,cv2.COLOR_RGB2GRAY)
    edges=cv2.Canny(cv2.GaussianBlur(gray,(5,5),0),45,130)
    edges=cv2.morphologyEx(edges,cv2.MORPH_CLOSE,cv2.getStructuringElement(cv2.MORPH_RECT,(9,9)))
    contours,_=cv2.findContours(edges,cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)
    sx=w/640;sy=h/360
    for contour in sorted(contours,key=cv2.contourArea,reverse=True)[:35]:
        x,y,cw,ch=cv2.boundingRect(contour);area=cw*ch/float(640*360);ratio=cw/max(1,ch)
        if area<.10 or area>.99 or not .48<=ratio<=2.55:continue
        x=max(0,x-2);y=max(0,y-2);cw=min(640-x,cw+4);ch=min(360-y,ch+4)
        out.append((int(x*sx),int(y*sy),int(cw*sx),int(ch*sy)))
    unique=[]
    for r in out:
        x,y,rw,rh=r;area=rw*rh/float(w*h);ratio=rw/max(1,rh)
        if area<.10 or area>1.001 or not .48<=ratio<=2.55:continue
        if not any(_rect_iou(r,q)>.92 for q in unique):unique.append(r)
    return unique[:70]

def _score(region):
    h,w=region.shape[:2]
    if h<80 or w<100:return 0.,{}
    scale=min(1.,320/max(w,h))
    if scale<1:region=cv2.resize(region,(max(1,int(w*scale)),max(1,int(h*scale))),interpolation=cv2.INTER_AREA)
    gray=cv2.cvtColor(region,cv2.COLOR_RGB2GRAY)
    binary=cv2.adaptiveThreshold(cv2.GaussianBlur(gray,(3,3),0),255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,9)
    count,labels,stats,centroids=cv2.connectedComponentsWithStats(binary,8)
    rh,rw=gray.shape;components=[]
    for i in range(1,count):
        x,y,cw,ch,area=stats[i]
        if 2<=cw<=rw*.16 and 3<=ch<=rh*.15 and 4<=area<=rh*rw*.003:
            components.append((int(x+cw/2),int(y+ch/2),int(cw),int(ch)))
    heights=[c[3] for c in components];tol=max(3,int(np.median(heights)*1.6)) if heights else 3;centers=[]
    for _,cy,_,_ in sorted(components,key=lambda c:c[1]):
        if not centers or abs(cy-centers[-1])>tol:centers.append(cy)
    kernel=cv2.getStructuringElement(cv2.MORPH_RECT,(max(12,rw//7),1))
    lines=cv2.morphologyEx(binary,cv2.MORPH_OPEN,kernel)
    line_count=sum(1 for y in range(rh) if np.count_nonzero(lines[y])>rw*.12)
    edge=cv2.Canny(gray,55,145);edge_density=float(np.count_nonzero(edge))/edge.size
    n=len(components);rows=len(centers)
    x_coverage=(max(c[0] for c in components)-min(c[0] for c in components))/max(1,rw) if len(components)>1 else 0.
    text_score=.45*min(1,n/24)+.35*min(1,rows/5)+.20*min(1,line_count/5)
    texture_score=min(1.,edge_density/.09);confidence=.82*text_score+.18*texture_score
    return confidence,{'components':n,'rows':rows,'lines':line_count,'edge_density':edge_density,'x_coverage':x_coverage}

def _motion_map(frame,previous_frame):
    h,w=frame.shape[:2]
    if previous_frame is None or previous_frame.shape[:2]!=(h,w):return None
    current=cv2.resize(frame,(320,180),interpolation=cv2.INTER_AREA)
    previous=cv2.resize(previous_frame,(320,180),interpolation=cv2.INTER_AREA)
    a=cv2.cvtColor(current,cv2.COLOR_RGB2GRAY);b=cv2.cvtColor(previous,cv2.COLOR_RGB2GRAY)
    return (cv2.absdiff(a,b)>22).astype(np.float32)

def _motion_fraction(motion,box,frame_shape):
    if motion is None:return 0.
    h,w=frame_shape[:2];x,y,rw,rh=box
    x1=max(0,min(motion.shape[1]-1,int(x/w*motion.shape[1])))
    y1=max(0,min(motion.shape[0]-1,int(y/h*motion.shape[0])))
    x2=max(x1+1,min(motion.shape[1],int((x+rw)/w*motion.shape[1])))
    y2=max(y1+1,min(motion.shape[0],int((y+rh)/h*motion.shape[0])))
    return float(motion[y1:y2,x1:x2].mean())

def _has_text(features):
    n=features.get('components',0);rows=features.get('rows',0);lines=features.get('lines',0)
    return (n>=7 and rows>=2) or (n>=4 and rows>=2 and lines>=2)

def detect_presentation(frame,previous_frame=None):
    """Return a candidate presentation crop and evidence, or None."""
    h,w=frame.shape[:2];motion=_motion_map(frame,previous_frame);best=None
    for x,y,rw,rh in _proposals(frame):
        area=rw*rh/float(w*h)
        if area<.10:continue
        roi=frame[y:y+rh,x:x+rw];confidence,features=_score(roi)
        if not _has_text(features):continue
        movement=_motion_fraction(motion,(x,y,rw,rh),frame.shape)
        penalty=.32*min(movement/.12,1.)
        spread=features.get('x_coverage',0.)
        score=confidence+.08*spread-.04*np.sqrt(area)-penalty
        if best is None or score>best[0]:
            best=(score,roi.copy(),(x/w,y/h,(x+rw)/w,(y+rh)/h),confidence,{**features,'motion':movement,'score':float(score)})
    if best is None:return None
    return best[1],best[2],float(best[3]),best[4]

def extract_region(frame,manual_crop,preferred_roi=None,previous_frame=None):
    """Manual crop is authoritative; automatic mode follows moving share panels."""
    x1,y1,x2,y2=manual_crop
    if manual_crop!=(0.,0.,1.,1.):
        h,w=frame.shape[:2];xa,ya,xb,yb=int(x1*w),int(y1*h),int(x2*w),int(y2*h)
        return frame[ya:yb,xa:xb].copy(),manual_crop,1.0,'manual'
    motion=_motion_map(frame,previous_frame)
    if preferred_roi is not None:
        h,w=frame.shape[:2];x1,y1,x2,y2=preferred_roi
        xa,ya,xb,yb=int(x1*w),int(y1*h),int(x2*w),int(y2*h)
        crop=frame[ya:yb,xa:xb]
        confidence,features=_score(crop) if crop.size else (0.,{})
        movement=_motion_fraction(motion,(xa,ya,xb-xa,yb-ya),frame.shape)
        if _has_text(features) and movement<.24:
            return crop.copy(),preferred_roi,float(confidence),'automatic'
    result=detect_presentation(frame,previous_frame)
    if result is None:return None
    image,roi,confidence,features=result
    return image,roi,confidence,'automatic'
