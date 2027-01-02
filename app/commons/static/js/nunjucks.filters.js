window.dayjs.extend(window.dayjs_plugin_calendar);
window.dayjs.locale('fr');

window.env = window.nunjucks.configure({autoescape: true});

env.addFilter('time', function (value) {
    return dayjs(value).format('HH[h]mm');
});

env.addFilter('isAfter', function (value, reference) {
    return dayjs(value).isAfter(reference);
});

// Same as Django's pluriel: in French, the plural starts at 2
env.addFilter('pluriel', function (value) {
    return Math.abs(value) >= 2 ? 's' : '';
});

env.addFilter('highlightAnchor', function (value, user) {
    if (user === '') {
        return value;
    }

    // Same as Django's highlight_anchor (\p{L}\p{N}_ matches Python's unicode \w).
    // Case is ignored, as for the notifications.
    // HTML tags are matched first and left as is, so that their attributes (e.g., href) are not altered.
    var escaped = user.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    var anchor = new RegExp('<[^>]*>|(?<!/)(@' + escaped + ')(?![\\p{L}\\p{N}_+-]|\\.[\\p{L}\\p{N}_+-])', 'giu');
    return value.replace(anchor, function (match, mention) {
        return mention ? '<span class="highlight">' + mention + '</span>' : match;
    });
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

// Day and time: "aujourd'hui à 14h05", "hier à 21h40", "il y a 3 jours à 18h23", then "le 12 déc. à 18h23"
env.addFilter('naturalMoment', function (value) {
    var date = dayjs(value);
    var today = dayjs();
    var days = today.startOf('day').diff(date.startOf('day'), 'day');
    var day;

    if (days < 2) {
        day = env.getFilter('naturalDay')(value);
    } else if (days < 7) {
        day = 'il y a ' + days + ' jours';
    } else {
        day = 'le ' + date.format(date.year() === today.year() ? 'D MMM' : 'D MMM YYYY');
    }
    return day + ' à ' + env.getFilter('time')(value);
});
