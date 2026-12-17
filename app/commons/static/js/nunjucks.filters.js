window.dayjs.extend(window.dayjs_plugin_calendar);
window.dayjs.extend(window.dayjs_plugin_relativeTime);
window.dayjs.locale('fr');

window.env = window.nunjucks.configure({autoescape: false});

env.addFilter('relativeDate', function (value) {
    return dayjs(value).fromNow();
});

env.addFilter('time', function (value) {
    return dayjs(value).format('HH[h]mm');
});

env.addFilter('isAfter', function (value, reference) {
    return dayjs(value).isAfter(reference);
});

env.addFilter('highlightAnchor', function (value, user) {
    if (user === '') {
        return value;
    }

    // Same as Django's highlight_anchor (\p{L}\p{N}_ matches Python's unicode \w)
    var escaped = user.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    var anchor = new RegExp('(?<!/)(@' + escaped + ')(?![\\p{L}\\p{N}_+-]|\\.[\\p{L}\\p{N}_+-])', 'gu');
    return value.replace(anchor, '<span class="highlight">$1</span>');
});

env.addFilter('naturalDay', function (value) {
    var date = dayjs(value);
    if (!date.isValid()) {
        return 'Invalid date';
    }
    var formatted = date.calendar(null, {
        sameDay: '[aujourd\'hui]',
        nextDay: '[demain]',
        nextWeek: 'dddd',
        lastDay: '[hier]',
        lastWeek: 'dddd D',
        sameElse: 'dddd D'
    });

    if (/\d/.test(formatted)) {
        var frenchMonths = ['jan.', 'fév.', 'mar.', 'avr.', 'mai.', 'jui.', 'jul.', 'aoû.', 'sep.', 'oct.', 'nov.', 'déc.'];
        return formatted + ' ' + frenchMonths[date.month()];
    }

    return formatted;
});
