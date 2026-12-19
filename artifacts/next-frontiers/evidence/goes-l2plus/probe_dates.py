import urllib.request, urllib.parse, xml.etree.ElementTree as ET, sys
NS={'s':'http://s3.amazonaws.com/doc/2006-03-01/'}
def count(bucket,prefix):
    q={'list-type':'2','prefix':prefix,'max-keys':'5'}
    url=f'https://{bucket}.s3.amazonaws.com/?'+urllib.parse.urlencode(q)
    try:
        with urllib.request.urlopen(url,timeout=20) as r: data=r.read()
    except Exception as e: return f'ERR {e}'
    root=ET.fromstring(data)
    keys=[e.findtext('s:Key','',NS) for e in root.findall('.//s:Contents',NS)]
    return keys
for bucket in ['noaa-goes19']:
    for date in ['2026/353/','2026/352/','2026/351/','2026/350/','2025/353/']:
        for hh in ['00/','12/','19/','20/','21/']:
            ks=count(bucket,f'ABI-L2-FDCM/{date}{hh}')
            print(date+hh, len(ks), ks[0] if ks else '')
    # May 2025 around DO15: 2025-05-21 is DOY 141
    for hh in ['15/','16/','17/','18/']:
        ks=count(bucket,f'ABI-L2-FDCM/2025/141/{hh}')
        print('2025/141/'+hh, len(ks), ks[0] if ks else '')
