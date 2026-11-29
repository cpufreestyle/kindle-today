// Kindle "Today" WAF app: habit check-off + todo mark-done.
// Stack rule (recipe): jQuery binding ONLY - native addEventListener never fires on this WebKit.
// probe build: execution breadcrumbs (remove after diagnosis)
try {
  localStorage.setItem('today_probe_run', String(Date.now()));
} catch (e) {}
try {
  localStorage.setItem('today_probe_jq', String(typeof window.$));
} catch (e2) {}
$(function () {
  try {
    localStorage.setItem('today_probe_ready', String(Date.now()));
  } catch (e3) {}
  var DAY = 86400000;

  function pad(n) {
    return ('0' + n).slice(-2);
  }

  function todayKey() {
    var d = new Date();
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  }

  function keyFor(d) {
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  }

  function load(k, def) {
    try {
      var v = localStorage.getItem(k);
      return v ? JSON.parse(v) : def;
    } catch (e) {
      return def;
    }
  }

  function save(k, v) {
    try {
      localStorage.setItem(k, JSON.stringify(v));
    } catch (e) {}
  }

  // First-load reload trick (mesquite scaling quirk, chess heritage).
  var boot = load('today_boot', 0);
  if (!boot || Date.now() - boot > 60000) {
    // one reload per launch (flag expires in 60s)
    save('today_boot', Date.now());
    window.location.reload();
    return;
  }

  try {
    window.kindle.messaging.sendMessage('com.lab126.chromebar', 'configureChrome', {
      appId: 'com.kindle.today',
      topNavBar: {
        template: 'title',
        title: '今日毕',
        buttons: [{ id: 'KPP_CLOSE', state: 'enabled', handling: 'system' }]
      },
      systemMenu: {
        clientParams: {
          profile: { name: 'default', items: [], selectionMode: 'none', closeOnUse: true }
        }
      }
    });
  } catch (eKindle) {}

  var hstate = load('today_habits', {});
  var doneIds = load('today_done', []);
  var pending = load('today_pending', []);
  var arch = load('today_arch', { d: '', items: [] });
  if (arch.d !== todayKey()) {
    arch = { d: todayKey(), items: [] };
  }

  function saveArch() {
    save('today_arch', arch);
  }

  // Archive rows: show only checked items whose row vanished from the fetched page
  // (cloud already filters completed). DOM-built, no HTML string concat.
  function renderArch() {
    var box = $('#arch');
    box.empty();
    arch.items.forEach(function (it) {
      if ($('.row.todo[data-id="' + it.id + '"]').length === 0) {
        var row = $('<div class="row todo done archive"></div>');
        var tag = $('<div class="tag"></div>').text(it.source);
        var nm = $('<div class="name"></div>').text(it.name);
        var ck = $('<div class="chk"></div>').text('\u2713');
        row.append(tag).append(nm).append(ck);
        box.append(row);
      }
    });
  }

  function applyHabits() {
    $('.row.habit').each(function () {
      var name = $(this).data('habit');
      var days = hstate[name] || {};
      var tk = todayKey();
      var done = !!days[tk];
      $(this).find('.chk').text(done ? '\u2713' : '');
      var streak = 0;
      var t = new Date();
      if (!done) {
        t.setTime(t.getTime() - DAY);
      }
      for (;;) {
        if (days[keyFor(t)]) {
          streak++;
          t.setTime(t.getTime() - DAY);
        } else {
          break;
        }
      }
      $(this).find('.streak').text(streak > 0 ? streak + '\u5929' : '\u2014');
    });
  }

  function applyTodos() {
    $('.row.todo').each(function () {
      var id = String($(this).data('id'));
      if (doneIds.indexOf(id) >= 0) {
        $(this).toggleClass('done', true);
        $(this).find('.chk').text('\u2713');
      }
    });
  }

  function updateStats() {
    var total = $('.row.habit').length;
    var doneH = 0;
    $('.row.habit').each(function () {
      var name = $(this).data('habit');
      var days = hstate[name] || {};
      if (days[todayKey()]) {
        doneH++;
      }
    });
    $('#s-hab').text(doneH + '/' + total);
    $('#s-done').text($('.row.todo.done').length);
    $('#s-todo').text($('.row.todo').length - $('.row.todo.done').length);
    var pct = total > 0 ? Math.round(doneH * 100 / total) : 0;
    $('#pfill').css('width', pct + '%');
  }

  applyHabits();
  applyTodos();
  renderArch();
  updateStats();

  $('.row.habit').on('click', function () {
    var name = $(this).data('habit');
    var tk = todayKey();
    var days = hstate[name] || (hstate[name] = {});
    days[tk] = !days[tk];
    if (!days[tk]) {
      delete days[tk];
    }
    save('today_habits', hstate);
    applyHabits();
    updateStats();
  });

  $('.row.todo').on('click', function () {
    var id = String($(this).data('id'));
    if (doneIds.indexOf(id) >= 0) {
      return;
    }
    doneIds.push(id);
    if (doneIds.length > 200) {
      doneIds = doneIds.slice(-200);
    }
    save('today_done', doneIds);
    arch.items.push({ source: $(this).data('source'), id: id, name: $(this).find('.name').text() });
    if (arch.items.length > 30) {
      arch.items = arch.items.slice(-30);
    }
    saveArch();
    var dup = false;
    var i;
    for (i = 0; i < pending.length; i++) {
      if (pending[i].id === id && pending[i].source === $(this).data('source')) {
        dup = true;
        break;
      }
    }
    if (!dup) {
      pending.push({ source: $(this).data('source'), id: id, list: $(this).data('list') || '', t: Date.now() });
      if (pending.length > 100) {
        pending = pending.slice(-100);
      }
      save('today_pending', pending);
    }
    $(this).toggleClass('done', true);
    $(this).find('.chk').text('\u2713');
    updateStats();
  });

  $('#rf').on('click', function () {
    location.reload();
  });
});
