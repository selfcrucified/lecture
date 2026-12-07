"""Heuristic adaptive detector for presentation regions in lecture recordings.

The detector is deliberately conservative: no text/layout evidence means no
slide. It proposes regions per frame, so a shared screen may move or resize.
"""
from __future__ import annotations
import cv2
import numpy as np

def _iou(a,b):
    ax,ay,aw,ah=a;bx,by,bw,bh=b
    x1=max(ax,bx);y1=max(ay,by);x2=min(ax+aw,bx+bw);y2=min(ay+ah,by+bh)
    inter=max(0,x2-x1)*max(0,y2-y1)
    return inter/max(1,aw*ah+bw*bh-inter)

def _proposals(frame):
    h,w=frame.shape[:2]
    out=[(0,0,w,h)]
    # Common conference layouts. These are proposals, not fixed crop settings.
    for frac in (.42,.50,.58,.66,.74,.82):
        cw=max(1,int(w*frac))
        for x in (0,(w-cw)//2,w-cw):
            for yf,yf_h in ((0,.94),(.04,.92),(.12,.76)):
                y=int(h*yf);ch=max(1,int(h*yf_h))
                out.append((x,y,cw,min(ch,h-y)))
    # Rectangular windows/panels found from image edges, including floating shares.
    small=cv2.resize(frame,(640,360),interpolation=cv2.INTER_AREA)
    gray=cv2.cvtColor(small,cv2.COLOR_RGB2GRAY)
    edges=cv2.Canny(cv2.GaussianBlur(gray,(5,5),0),45,130)
    edges=cv2.morphologyEx(edges,cv2.MORPH_CLOSE,cv2.getStructuringElement(cv2.MORPH_RECT,(9,9)))
    contours,_=cv2.findContours(edges,cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)
    scale_x=w/640;scale_y=h/360
    contours=sorted(contours,key=cv2.contourArea,reverse=True)[:35]
    for contour in contours:
        x,y,cw,ch=cv2.boundingRect(contour)
        area=cw*ch/float(640*360);ratio=cw/max(1,ch)
        if area<.10 or area>.99 or not .48<=ratio<=2.55:continue
        # Expand slightly to retain slide margins while avoiding conference chrome.
        x=max(0,x-2);y=max(0,y-2);cw=min(640-x,cw+4);ch=min(360-y,ch+4)
        out.append((int(x*scale_x),int(y*scale_y),int(cw*scale_x),int(ch*scale_y)))
    unique=[]
    for r in out:
        x,y,rw,rh=r;area=rw*rh/float(w*h);ratio=rw/max(1,rh)
        if area<.10 or area>1.001 or not .48<=ratio<=2.55:continue
        if not any(_iou(r,q)>.92 for q in unique):unique.append(r)
    return unique[:70]

def _score(region):
    h,w=region.shape[:2]
    if h<80 or w<100:return 0.,{}
    scale=min(1.,320/max(w,h))
    if scale<1:region=cv2.resize(region,(max(1,int(w*scale)),max(1,int(h*scale))),interpolation=cv2.INTER_AREA)
    gray=cv2.cvtColor(region,cv2.COLOR_RGB2GRAY)
    # Adaptive threshold works on both light and dark slide themes.
    binary=cv2.adaptiveThreshold(cv2.GaussianBlur(gray,(3,3),0),255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,9)
    count,labels,stats,centroids=cv2.connectedComponentsWithStats(binary,8)
    rh,rw=gray.shape
    components=[]
    for i in range(1,count):
        x,y,cw,ch,area=stats[i]
        if 2<=cw<=rw*.16 and 3<=ch<=rh*.15 and 4<=area<=rh*rw*.003:
            components.append((int(x+cw/2),int(y+ch/2),int(cw),int(ch)))
    # Text is usually arranged in several horizontal baselines.
    heights=[c[3] for c in components]
    tol=max(3,int(np.median(heights)*1.6)) if heights else 3
    centers=[]
    for _,cy,_,_ in sorted(components,key=lambda c:c[1]):
        if not centers or abs(cy-centers[-1])>tol:centers.append(cy)
    # Long horizontal rules and table rows are useful evidence too.
    kernel=cv2.getStructuringElement(cv2.MORPH_RECT,(max(12,rw//7),1))
    lines=cv2.morphologyEx(binary,cv2.MORPH_OPEN,kernel)
    line_count=sum(1 for y in range(rh) if np.count_nonzero(lines[y])>rw*.12)
    edge=cv2.Canny(gray,55,145)
    edge_density=float(np.count_nonzero(edge))/edge.size
    n=len(components);rows=len(centers)
    x_coverage=(max((c[0] for c in components))-min((c[0] for c in components)))/max(1,rw) if len(components)>1 else 0.
    text_score=.45*min(1,n/24)+.35*min(1,rows/5)+.20*min(1,line_count/5)
    texture_score=min(1.,edge_density/.09)
    confidence=.82*text_score+.18*texture_score
    return confidence,{'components':n,'rows':rows,'lines':line_count,'edge_density':edge_density,'x_coverage':x_coverage}

def detect_presentation(frame):
    """Return (cropped RGB image, normalized ROI, confidence, source) or None."""
    h,w=frame.shape[:2]
    best=None
    for x,y,rw,rh in _proposals(frame):
        area=rw*rh/float(w*h)
        # Avoid treating tiny chat bubbles, names and meeting controls as slides.
        if area<.10:continue
        roi=frame[y:y+rh,x:x+rw]
        confidence,features=_score(roi)
        n=features.get('components',0);rows=features.get('rows',0);lines=features.get('lines',0)
        if not ((n>=7 and rows>=2) or (n>=4 and rows>=2 and lines>=2)):continue
        # Prefer the largest region when evidence is comparable.
        x_centers=[c[0] for c in []]
        # Penalize large frames that contain the slide plus unrelated webcam/UI.
        x_spread=features.get('x_coverage',0.)
        score=confidence+.08*x_spread-.04*np.sqrt(area)
        if best is None or score>best[0]:
            norm=(x/w,y/h,(x+rw)/w,(y+rh)/h)
            best=(score,roi.copy(),norm,confidence,features)
    if best is None:return None
    return best[1],best[2],float(best[3]),best[4]

def extract_region(frame,manual_crop,preferred_roi=None):
    """Manual crop is authoritative; otherwise discover a presentation region."""
    x1,y1,x2,y2=manual_crop
    if manual_crop!=(0.,0.,1.,1.):
        h,w=frame.shape[:2]
        x1i,y1i,x2i,y2i=int(x1*w),int(y1*h),int(x2*w),int(y2*h)
        return frame[y1i:y2i,x1i:x2i].copy(),manual_crop,1.0,'manual'
    if preferred_roi is not None:
        h,w=frame.shape[:2];x1,y1,x2,y2=preferred_roi
        crop=frame[int(y1*h):int(y2*h),int(x1*w):int(x2*w)]
        confidence,features=_score(crop) if crop.size else (0.,{})
        n=features.get('components',0);rows=features.get('rows',0);lines=features.get('lines',0)
        if (n>=7 and rows>=2) or (n>=4 and rows>=2 and lines>=2):
            return crop.copy(),preferred_roi,float(confidence),'automatic'
    result=detect_presentation(frame)
    if result is None:return None
    image,roi,confidence,_=result
    return image,roi,confidence,'automatic'
