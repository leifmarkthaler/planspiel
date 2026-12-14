// Planspiel Studio - code and JSON in the page.
//
//   <pre data-json>...</pre>          JSON: a tree (jsontree.js) or the text in colours
//                                     (CodeMirror), switched in a small bar - for every JSON
//                                     view on the page at once; the choice is kept
//   <pre data-code="yaml|python">     code in colours, read-only (CodeMirror)
//   <textarea data-editor="python|yaml">  an editor (CodeMirror) - the textarea stays the
//                                     form's field and is kept up to date on every change
//
// Everything works from the server's HTML alone: without JavaScript or CodeMirror the
// <pre> and <textarea> stay as they are. Content HTMX swaps in later is set up the same
// way (htmx.onLoad). A view in a hidden part of the page (a closed <details>, a step not
// selected) is drawn when it comes into sight.
(function () {
    const VIEW_KEY = 'planspiel.studio.json-view';
    const MODES = {python: 'python', yaml: 'yaml', json: {name: 'javascript', json: true}};

    const hasCM = () => typeof window.CodeMirror === 'function';
    const savedView = () => { try { return localStorage.getItem(VIEW_KEY) || 'tree'; } catch (e) { return 'tree'; } };
    const saveView = v => { try { localStorage.setItem(VIEW_KEY, v); } catch (e) { /* private mode */ } };

    // drawn once visible: CodeMirror measures itself and cannot do so while hidden
    const pending = new Map();
    const sight = 'IntersectionObserver' in window ? new IntersectionObserver(entries => {
        for (const e of entries) {
            if (!e.isIntersecting) continue;
            const draw = pending.get(e.target);
            pending.delete(e.target);
            sight.unobserve(e.target);
            if (draw) draw();
            e.target.querySelectorAll('.CodeMirror').forEach(el => el.CodeMirror && el.CodeMirror.refresh());
        }
    }) : null;
    function whenVisible(el, draw) {
        if (!sight || el.offsetParent !== null) { draw(); return; }
        pending.set(el, draw);
        sight.observe(el);
    }

    function readOnly(holder, text, mode) {
        return CodeMirror(holder, {value: text, mode: MODES[mode] || null, readOnly: true, lineNumbers: true,
                                   lineWrapping: true, viewportMargin: Infinity});
    }

    function jsonBlock(pre) {
        let value;
        try { value = JSON.parse(pre.textContent); } catch (e) { return; }     // not JSON: left as text
        const box = document.createElement('div');
        box.className = 'sj ' + [...pre.classList].map(c => 'sj-' + c).join(' ');
        const bar = document.createElement('div');
        bar.className = 'sj-bar';
        bar.innerHTML = '<button type="button" data-view="tree" title="Show as a tree">Tree</button>' +
                        '<button type="button" data-view="text" title="Show as text">Text</button>';
        const tree = document.createElement('div');
        tree.className = 'sj-tree';
        const text = document.createElement('div');
        text.className = 'sj-text';
        box.append(bar, tree, text);
        pre.replaceWith(box);
        let treeBuilt = false, textBuilt = false;
        const show = view => {
            if (view === 'text' && !hasCM()) view = 'tree';
            if (view === 'tree' && !treeBuilt && typeof window.jsonTree === 'function') {
                jsonTree(tree, value, {open: 1, example: pre.dataset.jsonOpen !== 'root'});
                if (box.previousElementSibling && box.previousElementSibling.matches('[data-tree-filter]')) filterTree(box);
                treeBuilt = true;
            }
            if (view === 'text' && !textBuilt) {
                whenVisible(text, () => readOnly(text, JSON.stringify(value, null, 2), 'json'));
                textBuilt = true;
            }
            tree.hidden = view !== 'tree';
            text.hidden = view !== 'text';
            bar.querySelectorAll('[data-view]').forEach(b => b.classList.toggle('on', b.dataset.view === view));
            if (view === 'text') text.querySelectorAll('.CodeMirror').forEach(el => el.CodeMirror.refresh());
        };
        if (!hasCM()) bar.querySelector('[data-view=text]').hidden = true;
        box._show = show;
        bar.addEventListener('click', e => {               // one switch, every JSON view on the page
            const b = e.target.closest('[data-view]');
            if (!b) return;
            saveView(b.dataset.view);
            document.querySelectorAll('.sj').forEach(other => other._show && other._show(b.dataset.view));
        });
        show(savedView());
    }

    function codeBlock(pre) {
        if (!hasCM()) return;
        const holder = document.createElement('div');
        holder.className = 'sc ' + [...pre.classList].map(c => 'sc-' + c).join(' ');
        const text = pre.textContent.replace(/\n$/, '');
        pre.replaceWith(holder);
        whenVisible(holder, () => readOnly(holder, text, pre.dataset.code));
    }

    function editor(area) {
        if (!hasCM() || area.dataset.cm) return;
        area.dataset.cm = '1';
        const indent = area.dataset.editor === 'python' ? 4 : 2;
        const cm = CodeMirror.fromTextArea(area, {
            mode: MODES[area.dataset.editor] || null, lineNumbers: true, indentUnit: indent, tabSize: indent,
            viewportMargin: Infinity,
            extraKeys: {Tab: c => c.somethingSelected() ? c.indentSelection('add') : c.replaceSelection(' '.repeat(indent))},
        });
        cm.on('change', () => {                    // the form (and HTMX) read the textarea
            cm.save();
            area.dispatchEvent(new Event('input', {bubbles: true}));
        });
        cm.getWrapperElement().setAttribute('aria-label', area.getAttribute('aria-label') || area.name);
    }

    // ------------------------------------------------------------ a filter above a tree (the hidden truth)
    function filterTree(box) {
        const input = box.previousElementSibling.querySelector('input');
        const count = box.previousElementSibling.querySelector('.filter-count');
        const q = input.value.trim().toLowerCase();
        const root = box.querySelector('.sj-tree > .jt-node');
        if (!root || !root._jt) return;
        const kids = root.querySelectorAll(':scope > .jt-children > .jt-node');
        let shown = 0;
        kids.forEach(k => {
            const v = k._jt ? JSON.stringify(k._jt.value) : k.textContent;
            const hit = !q || ((k.querySelector('.jt-row').title || '') + ' ' + v).toLowerCase().includes(q);
            k.hidden = !hit;
            shown += hit ? 1 : 0;
        });
        count.textContent = q ? `${shown} of ${kids.length}` : `${kids.length}`;
    }

    function treeFilter(bar) {
        const input = bar.querySelector('input');
        input.addEventListener('input', () => {
            const box = bar.nextElementSibling;
            if (box && box.classList.contains('sj')) {
                if (box._show) box._show('tree');          // the filter works on the tree
                filterTree(box);
            }
        });
    }

    // ------------------------------------------------------------ the split view's divider
    const SPLIT_KEY = 'planspiel.studio.split';
    function splitHandle(handle) {
        const body = handle.parentElement;
        const set = pct => {
            pct = Math.max(25, Math.min(75, pct));
            body.style.setProperty('--split', pct + '%');
            handle.setAttribute('aria-valuenow', String(Math.round(pct)));
            return pct;
        };
        let saved = 50;
        try { saved = parseFloat(localStorage.getItem(SPLIT_KEY)) || 50; } catch (e) { /* private mode */ }
        set(saved);
        const keep = pct => { try { localStorage.setItem(SPLIT_KEY, String(pct)); } catch (e) { /* */ } refreshAll(body); };
        handle.addEventListener('pointerdown', e => {
            e.preventDefault();
            handle.setPointerCapture(e.pointerId);
            const box = body.getBoundingClientRect();
            const move = ev => set((ev.clientX - box.left) / box.width * 100);
            const up = ev => {
                handle.removeEventListener('pointermove', move);
                handle.removeEventListener('pointerup', up);
                keep(set((ev.clientX - box.left) / box.width * 100));
            };
            handle.addEventListener('pointermove', move);
            handle.addEventListener('pointerup', up);
        });
        handle.addEventListener('keydown', e => {
            if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
            e.preventDefault();
            const now = parseFloat(body.style.getPropertyValue('--split')) || 50;
            keep(set(now + (e.key === 'ArrowLeft' ? -5 : 5)));
        });
    }
    const refreshAll = root => root.querySelectorAll('.CodeMirror').forEach(el => el.CodeMirror && el.CodeMirror.refresh());

    // ------------------------------------------------------------ the draft editor: what is not saved, what is out of date
    // Unsaved, each tracked on its own: the source, visual edits not yet applied, the experiment, the title.
    // The server says what its render already differs in from the saved revision (data-unsaved - e.g.
    // after Apply); changes since the render are compared with each field's value as rendered. Only a
    // successful Save clears them (data-save="ok"); a refused save leaves everything as it is.
    function draftEditor(ed) {
        const form = ed.querySelector('#draft-form');
        const field = name => form.querySelector(`[name="${name}"]`);
        const changed = el => !!el && el.value !== el.defaultValue;
        const visualFields = () => [...form.querySelectorAll('input[name^="e:"]')];
        const dirty = () => {
            const flags = new Set((ed.dataset.unsaved || '').split(' ').filter(Boolean));
            const out = [];
            if (flags.has('source') || changed(field('source'))) out.push('source');
            if (visualFields().some(changed)) out.push('visual');
            if (flags.has('experiment') || changed(field('experiment'))) out.push('experiment');
            if (flags.has('title') || changed(field('title'))) out.push('title');
            return out;
        };
        const show = () => {
            const d = dirty(), mark = ed.querySelector('#dirty');
            const labels = JSON.parse(mark.dataset.labels);
            mark.textContent = d.length ? 'Not saved: ' + d.map(k => labels[k]).join(', ') : 'All changes saved';
            mark.classList.toggle('has-changes', d.length > 0);
            ed.classList.toggle('is-dirty', d.length > 0);
            const unsavedForSnapshot = d.length > 0;
            const snap = ed.querySelector('#snapshot-btn');
            if (snap) {
                snap.disabled = unsavedForSnapshot;
                snap.title = unsavedForSnapshot ? 'Save first - a snapshot freezes the draft as saved'
                                                : 'Freeze the draft as saved - model and experiment - to preview or run it in Gleitzeit';
            }
            // (the saved revision's checks read "not in revision N" from #editor.is-dirty - a class on the
            // swapped-in #check-ready would be reset by HTMX settling it)
            window.__studioDirty = d;
        };
        const stale = kinds => kinds.forEach(k => ed.querySelectorAll(`[data-check="${k}"]`).forEach(el => {
            if (el.id ? el.dataset.checked === 'yes' : true) el.classList.add('stale');
        }));
        form.addEventListener('input', e => {
            const name = e.target.name;
            if (name === 'source') {
                stale(['model', 'experiment']);
                const pane = ed.querySelector('.visual-pane');
                if (pane && changed(field('source'))) {           // the visual fields describe another text now
                    pane.classList.add('stale');
                    pane.querySelector('.stale-note').hidden = false;
                    const apply = ed.querySelector('[data-apply]');
                    if (apply) { apply.disabled = true; apply.title = 'The source changed - update the view from the source first'; }
                }
            } else if (name === 'experiment') {
                stale(['experiment']);
            }
            show();
        });
        show();
    }

    // Update view from source: visual edits not yet applied would be discarded - asked first
    document.addEventListener('htmx:confirm', e => {
        const el = e.detail.elt;
        if (!el.matches || !el.matches('[data-guard-visual]')) return;
        const ed = el.closest('#editor');
        const pending = ed && [...ed.querySelectorAll('input[name^="e:"]')].some(i => i.value !== i.defaultValue);
        if (!pending) return;
        e.preventDefault();
        if (confirm('Discard the visual edits that were not applied, and rebuild the view from the source?')) e.detail.issueRequest(true);
    });

    // a successful save: what was sent is the saved revision now (visual edits not applied stay unsaved)
    document.addEventListener('htmx:afterSwap', e => {
        const ok = e.detail.target && e.detail.target.querySelector && e.detail.target.querySelector('[data-save="ok"]');
        if (!ok) return;
        const ed = e.detail.target.closest('#editor');
        if (!ed) return;
        ['source', 'experiment', 'title'].forEach(n => {
            const el = ed.querySelector(`#draft-form [name="${n}"]`);
            if (el) el.defaultValue = el.value;
        });
        ed.dataset.unsaved = '';
        ed.querySelector('#draft-form').dispatchEvent(new Event('input'));
    });

    // leaving with unsaved changes: the browser asks
    window.addEventListener('beforeunload', e => {
        const ed = document.getElementById('editor');
        if (!ed || !ed.classList.contains('is-dirty')) return;
        e.preventDefault();
        e.returnValue = '';
    });

    function setUp(root) {
        root.querySelectorAll('[data-tree-filter]').forEach(treeFilter);
        root.querySelectorAll('pre[data-json]').forEach(jsonBlock);
        root.querySelectorAll('pre[data-code]').forEach(codeBlock);
        root.querySelectorAll('textarea[data-editor]').forEach(editor);
        root.querySelectorAll('.split-handle').forEach(splitHandle);
        const ed = root.id === 'editor' ? root : root.querySelector && root.querySelector('#editor');
        if (ed) draftEditor(ed);
    }

    // a <details> opened: views drawn in it while closed are measured again
    document.addEventListener('toggle', e => {
        if (e.target.open) e.target.querySelectorAll('.CodeMirror').forEach(el => el.CodeMirror.refresh());
    }, true);

    if (window.htmx) htmx.onLoad(setUp);                 // the page, and every swap
    else document.addEventListener('DOMContentLoaded', () => setUp(document));
})();
