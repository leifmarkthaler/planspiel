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
                jsonTree(tree, value, {open: 1});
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
        cm.on('change', () => cm.save());          // the form (and HTMX) read the textarea
        cm.getWrapperElement().setAttribute('aria-label', area.getAttribute('aria-label') || area.name);
    }

    function setUp(root) {
        root.querySelectorAll('pre[data-json]').forEach(jsonBlock);
        root.querySelectorAll('pre[data-code]').forEach(codeBlock);
        root.querySelectorAll('textarea[data-editor]').forEach(editor);
    }

    // a <details> opened: views drawn in it while closed are measured again
    document.addEventListener('toggle', e => {
        if (e.target.open) e.target.querySelectorAll('.CodeMirror').forEach(el => el.CodeMirror.refresh());
    }, true);

    if (window.htmx) htmx.onLoad(setUp);                 // the page, and every swap
    else document.addEventListener('DOMContentLoaded', () => setUp(document));
})();
