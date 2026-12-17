from structure import parse,index

def test_groups():
    html="""<form id="calc"><label for="qty">Quantity</label><input id="qty">
    <output id="total" for="qty price"></output></form>
    <button id="refresh" form="calc" aria-controls="details total">Refresh</button>
    <section id="details"></section>"""
    groups=parse(html,[dict(selector='#qty'),dict(selector='#refresh')])
    assert len(groups)==1
    controls=index(groups)
    assert controls['#qty']['label']=='Quantity'
    assert controls['#qty']['links']==[dict(target='#total',via='output for')]
    assert [v['target'] for v in controls['#refresh']['links']]==['#details','#total']

def test_ambiguous_ids():
    html='<nav><a id="go" href="#dup">Details</a></nav><div id="dup"></div><div id="dup"></div>'
    assert not index(parse(html,[dict(selector='#go')]))['#go']['links']

def test_tabs_and_bootstrap():
    html="""<div role="tablist"><button id="a"></button><button id="b" data-bs-target="#out"></button></div>
    <aside id="x" role="tabpanel" aria-labelledby="a"></aside><div id="out"></div>"""
    data=index(parse(html,[dict(selector='#a'),dict(selector='#b')]))
    assert data['#a']['links'][0]['target']=='#x'
    assert data['#b']['links'][0]['target']=='#out'
