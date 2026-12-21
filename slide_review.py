"""Conservative adjacent-slide review: preserve real content and document scrolling."""
from collections import Counter
import re, math
import cv2
import numpy as np
from slide_detection import ocr_evidence

def dialog_text(text):
    t=' '.join(str(text).casefold().replace('ё','е').split())
    return bool(re.search(r'\b(?:мастер\s+активации\s+microsoft\s+office|microsoft\s+office\s+профессиональный\s+плюс|activate\s+microsoft\s+office)\b',t)
        or ("microsoft" in t and ("сохранить изменения" in t or "не активирован" in t))
        or ("сохранить изменения" in t and ("не сохранять" in t or "отмена" in t))
        or ("разрешить доступ" in t and "приложение" in t))

def signature(frame):
    return cv2.GaussianBlur(cv2.resize(frame,(480,270),interpolation=cv2.INTER_AREA),(3,3),.65)

def tokens(t):
    return re.findall(r'[^\W_]+',str(t).casefold().replace('ё','е'))

def text_overlap(a,b):
    x,y=Counter(tokens(a)),Counter(tokens(b))
    common=sum((x&y).values());n=sum(x.values());m=sum(y.values())
    if not n or not m:return 0.
    return 2*common/(n+m)

def number_tokens(s):
    return Counter(t for t in tokens(s) if any(c.isdigit() for c in t))

def _registered(a,b):
    ga=cv2.cvtColor(a,cv2.COLOR_RGB2GRAY).astype(np.float32)
    gb=cv2.cvtColor(b,cv2.COLOR_RGB2GRAY).astype(np.float32)
    (dx,dy),response=cv2.phaseCorrelate(ga,gb)
    if not math.isfinite(dx+dy+response):return None
    h,w=a.shape[:2]
    # Small translations are best corrected without another interpolation.
    if response>=.72 and max(abs(dx),abs(dy))<=5:
        aligned=cv2.warpAffine(b,np.float32([[1,0,-round(dx)],[0,1,-round(dy)]]),(w,h),flags=cv2.INTER_NEAREST,borderMode=cv2.BORDER_REPLICATE)
        return aligned,float(response),max(abs(dx),abs(dy))
    # Office edit/full-screen scale changes. Affine registration is accepted
    # only in a very narrow range; it cannot turn different pages into a match.
    try:
        warp=np.eye(2,3,dtype=np.float32)
        quality,warp=cv2.findTransformECC(ga/255.,gb/255.,warp,cv2.MOTION_AFFINE,(cv2.TERM_CRITERIA_EPS|cv2.TERM_CRITERIA_COUNT,32,1e-5),None,5)
    except cv2.error:return None
    if (quality<.93 or not np.isfinite(warp).all() or
        max(abs(float(warp[0,0])-1),abs(float(warp[1,1])-1))>.075 or
        max(abs(float(warp[0,1])),abs(float(warp[1,0])))>.025 or
        max(abs(float(warp[0,2])),abs(float(warp[1,2])))>20):return None
    aligned=cv2.warpAffine(b,warp,(w,h),flags=cv2.INTER_LINEAR|cv2.WARP_INVERSE_MAP,borderMode=cv2.BORDER_REPLICATE)
    return aligned,float(quality),max(abs(float(warp[0,2])),abs(float(warp[1,2])))

def compare_pages(a,b,ta,tb):
    """Return a review reason only for adjacent, text-supported visual duplicates.
    Text or number changes and distinct illustrations remain separate."""
    overlap=text_overlap(ta,tb)
    if overlap<.83 or min(len(tokens(ta)),len(tokens(tb)))<3:return None
    na,nb=number_tokens(ta),number_tokens(tb)
    if na!=nb:return None
    aligned=_registered(a,b)
    if aligned is None:return None
    b,response,shift=aligned
    a=a[7:-7,7:-7];b=b[7:-7,7:-7]
    ga=cv2.cvtColor(a,cv2.COLOR_RGB2GRAY);gb=cv2.cvtColor(b,cv2.COLOR_RGB2GRAY)
    ea=cv2.Canny(ga,45,110)>0;eb=cv2.Canny(gb,45,110)>0
    k=np.ones((3,3),np.uint8)
    da=cv2.dilate(ea.astype(np.uint8),k)>0;db=cv2.dilate(eb.astype(np.uint8),k)>0
    add=eb&~da;lost=ea&~db
    edge=float((add.sum()+lost.sum())/max(1,ea.sum()+eb.sum()))
    sm=cv2.absdiff(cv2.GaussianBlur(a,(5,5),1),cv2.GaussianBlur(b,(5,5),1)).max(axis=2)
    changed=float((sm>18).mean());mean=float(sm.mean())
    # Very high text overlap plus globally similar registered page. The
    # lower overlap path has tighter visual requirements to avoid swallowing
    # actual additions. Never use text alone to compare charts.
    if response>=.87 and edge<=.038 and changed<=.065 and mean<=6:
        if overlap>=.93 or (overlap>=.86 and edge<=.023 and changed<=.045):
            return 'aligned/selection duplicate'
    return None

def menu_text(text):
    t=' '.join(str(text).casefold().replace('ё','е').split())
    # PDF editor OCR variants of "Копировать текст"; require independent
    # toolbar labels as context, not a standalone instruction on a slide.
    return bool(re.search(r'\bкопировать\s+те(?:кст|ст|т)\b',t)
                and 'редактировать' in t and 'преобразовать' in t)

def popup_relation(a,b,ta,tb):
    """Discard a known PDF context menu only if the page underneath agrees."""
    if not menu_text(tb) or menu_text(ta) or text_overlap(ta,tb)<.60:return None
    d=cv2.absdiff(a,b).max(axis=2)
    if float((d>24).mean())<=.10:return 'PDF context menu over matching page'
    return None

def occlusion_box(a,b,ta,tb):
    """Return a suspected local change in signature coordinates, never a deletion decision."""
    if text_overlap(ta,tb)<.60:return None
    d=cv2.absdiff(a,b).max(axis=2)
    m=(d>24).astype(np.uint8)*255
    pixels=int(np.count_nonzero(m));area=m.size
    if not .015*area<=pixels<=.13*area:return None
    closed=cv2.morphologyEx(m,cv2.MORPH_CLOSE,np.ones((13,13),np.uint8))
    contours,_=cv2.findContours(closed,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    if not contours:return None
    c=max(contours,key=cv2.contourArea)
    x,y,w,h=cv2.boundingRect(c)
    if w<45 or h<28 or w*h>.36*area:return None
    if (cv2.contourArea(c)/max(1,w*h)>=.72 and
            np.count_nonzero(m[y:y+h,x:x+w])/max(1,pixels)>=.82):
        return x,y,w,h
    return None


def suspected_occlusion(a,b,ta,tb):
    return occlusion_box(a,b,ta,tb) is not None


def local_word_dialog_box(a,b,ta,tb):
    """Only inspect a localized change with a nearly identical underlying page."""
    box=occlusion_box(a,b,ta,tb)
    if box is None:return None
    x,y,w,h=box
    diff=cv2.absdiff(a,b).max(axis=2)>24
    outside=int(diff.sum())-int(diff[y:y+h,x:x+w].sum())
    if outside/diff.size>.0025:return None
    return box


def word_save_dialog(text):
    """Independent Word title, buttons and save-question evidence; no fuzzy guessing."""
    t=' '.join(str(text).casefold().replace('ё','е').split())
    return ('microsoft word' in t and 'не сохранять' in t and 'отмена' in t
            and ('изменения' in t or ('копия' in t and 'файла' in t)))


def border_crop_duplicate(a,b,ta,tb):
    """Recognize a tiny change of crop, using native pixels rather than a stretched signature.

    Only allow integer containment and uniform extra strips. A changed digit,
    annotation, diagram, or scrolled page must remain distinct.
    """
    overlap=text_overlap(ta,tb)
    if overlap<.92 or min(len(tokens(ta)),len(tokens(tb)))<15:return None
    na,nb=number_tokens(ta),number_tokens(tb)
    # OCR may invent a single digit in a picture after recropping, but
    # conflicting or multi-digit numbers are never ignored.
    left,right=na-nb,nb-na
    if (left and right) or any(not re.fullmatch(r'\d',t) for t in (left+right)):return None
    if a.shape[:2]==b.shape[:2]:return None
    ah,aw=a.shape[:2];bh,bw=b.shape[:2]
    if min(ah,aw,bh,bw)<320:return None
    if ah<=bh and aw<=bw:small,big=a,b
    elif bh<=ah and bw<=aw:small,big=b,a
    else:return None
    h,w=small.shape[:2];H,W=big.shape[:2]
    if H-h>min(8,.015*h) or W-w>min(8,.015*w):return None
    g1=cv2.cvtColor(small,cv2.COLOR_RGB2GRAY);g2=cv2.cvtColor(big,cv2.COLOR_RGB2GRAY)
    quality=cv2.matchTemplate(g2,g1,cv2.TM_CCOEFF_NORMED)
    _,best,_,(x,y)=cv2.minMaxLoc(quality)
    if best<.999:return None
    strips=(big[:y],big[y+h:],big[y:y+h,:x],big[y:y+h,x+w:])
    # All extra pixels belong to a flat margin, not a cropped-out part of a diagram.
    if any(part.size and int(part.max())-int(part.min())>12 for part in strips):return None
    aligned=big[y:y+h,x:x+w]
    diff=cv2.absdiff(small,aligned).max(axis=2)
    if float(diff.mean())>3 or int(diff.max())>45 or float((diff>35).mean())>.00002:return None
    blurred=cv2.absdiff(cv2.GaussianBlur(small,(3,3),.65),
                        cv2.GaussianBlur(aligned,(3,3),.65)).max(axis=2)
    if int(blurred.max())>24:return None
    return 'native-pixel border crop duplicate'


def suspected_near_duplicate(a,b,ta,tb):
    """Audit only: very similar adjacent pages rejected by conservative dedup."""
    return (text_overlap(ta,tb)>=.80 and min(len(tokens(ta)),len(tokens(tb)))>=12
            and float((cv2.absdiff(a,b).max(axis=2)>24).mean())<=.012)
