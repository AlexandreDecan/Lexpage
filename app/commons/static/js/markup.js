
// Initialize toolbars
$(document).ready(function (){
    var i, target;
    target = $("textarea.markup-input.markup-input-markdown");
    for (i = 0; i<target.length ; i++) {
        attach_toolbar($(target[i]), MARKDOWN_name);
    }
    target = $("textarea.markup-input.markup-input-bbcode");
    for (i = 0; i<target.length ; i++) {
        attach_toolbar($(target[i]), BBCODE_name);
    }
});



//////////////////////////////////////////////

function getSelectedTextWithin(el) {
    // Return the text that is currently selected in given element
    var selectedText = "";
    if (typeof window.getSelection != "undefined") {
        var sel = window.getSelection(), rangeCount;
        if ( (rangeCount = sel.rangeCount) > 0 ) {
            var range = document.createRange();
            for (var i = 0, selRange; i < rangeCount; ++i) {
                range.selectNodeContents(el);
                selRange = sel.getRangeAt(i);
                if (selRange.compareBoundaryPoints(range.START_TO_END, range) == 1 && selRange.compareBoundaryPoints(range.END_TO_START, range) == -1) {
                    if (selRange.compareBoundaryPoints(range.START_TO_START, range) == 1) {
                        range.setStart(selRange.startContainer, selRange.startOffset);
                    }
                    if (selRange.compareBoundaryPoints(range.END_TO_END, range) == -1) {
                        range.setEnd(selRange.endContainer, selRange.endOffset);
                    }
                    selectedText += range.toString();
                }
            }
        }
    } else if (typeof document.selection != "undefined" && document.selection.type == "Text") {
        var selTextRange = document.selection.createRange();
        var textRange = selTextRange.duplicate();
        textRange.moveToElementText(el);
        if (selTextRange.compareEndPoints("EndToStart", textRange) == 1 && selTextRange.compareEndPoints("StartToEnd", textRange) == -1) {
            if (selTextRange.compareEndPoints("StartToStart", textRange) == 1) {
                textRange.setEndPoint("StartToStart", selTextRange);
            }
            if (selTextRange.compareEndPoints("EndToEnd", textRange) == -1) {
                textRange.setEndPoint("EndToEnd", selTextRange);
            }
            selectedText = textRange.text;
        }
    }
    return selectedText;
};


function get_suitable_quote(pos, text) {
    /* Given a position and a text, return the position of the most nested quote such that
     the start of this quote is before given position, and its end is after given position. */
    var quotes_re = /(\[quote(=.+?)?\])|(\[\/quote\])/g;
    var quotes = new Array();   // Array of starting positions

    while ((match = quotes_re.exec(text)) != null) {
        // First quote after our position
        if (pos <= match.index) {
            // Are we inside a non-closed [quote]?
            if (quotes.length > 0) {
                /* Change to quotes.length == 1 if you don't want to split quotes whose depth is > 1. */
                return quotes[quotes.length - 1];
            } else {
                return -1;
            }
        }

        // [/quote] found
        if (match[0].indexOf("/") > 0) {
            if (quotes.length > 0) {
                // Remove the associated starting [quote]
                quotes.pop();
            } else {
                return -1;
            }
        } else { // [quote] found
            quotes.push(match.index);
        }
    }

    return -1;
};


function bbcode_quote_handler(target, event, lastKeyWasEnter) {
    /* Split a [quote] block (if it exists) in two parts on double enter */
    if (event.keyCode != 13) {
        return false;
    } else {
        target = target.get()[0];

        var pos = target.selectionStart;
        var text = target.value;
        var quote_pos = get_suitable_quote(pos, text);
        if (quote_pos >= 0) {
            if (!lastKeyWasEnter) {
                return true;
            } else {
                var opening_tag = text.slice(quote_pos, text.indexOf("]", quote_pos) + 1);
                var closing_tag = "[/quote]";
                var text_prefix = text.substring(0, pos - 1);
                var text_suffix = text.substring(pos, text.length);

                target.value = text_prefix + closing_tag + "\n\n\n\n" + opening_tag + text_suffix;
                target.selectionStart = pos + closing_tag.length + 1;
                target.selectionEnd = pos + closing_tag.length + 1;

                return false;
            }
        } else {
            return false;
        }
    }
};


function board_add_quote(messageid, url, target) {
    /* Quote message #messageid in given target.
    Message retrieval endpoint must be specified using `url`.
     */
    function prepare_quoted_text(author, text) {
        var message = "[quote="+author["username"]+"]\n"+text+"\n[/quote]\n\n\n";
        // Do not copy img and embed objects.
        var regex1 = new RegExp("\\[img\\](.+?)\\[/img\\]", "g");
        var regex2 = new RegExp("\\[embed\\](.+?)\\[/embed\\]", "g");
        message = message.replace(regex1, "[url]$1[/url]");
        message = message.replace(regex2, "[url]$1[/url]");
        return message;
    }

    // Check if there is a selection in current message
    var text = getSelectedTextWithin($("#"+messageid).get()[0]);

    $.get(url)
        .done(function(data) {
            target = $(target);
            var message;

            // Use the selected text if any, or the whole message otherwhise
            if (text.length > 0) {
                message = prepare_quoted_text(data['author'], text);
            } else {
                message = prepare_quoted_text(data['author'], data['text']);
            }
            target.val(target.val() + message);
        });
};


function board_selection_quote(target) {
    /* Display a floating button next to the text selected in a message, that adds
    the selected passage to the quoted parts in given target.
     */
    var button = $('<button>', {"type": "button", "class": "btn btn-sm btn-primary board-selection-quote"})
        .append($('<span>', {"class": "fa-regular fa-comments"}))
        .append(" Citer")
        .hide()
        .appendTo("body");
    var message = null;     // .message-content containing the current selection
    var pointerDown = false;
    var timer = null;

    function hide() {
        message = null;
        button.hide();
    }

    function containing_message(node) {
        return $(node).closest(".board-message .message-text").closest(".message-content").get(0);
    }

    function update() {
        var sel = window.getSelection();
        if (sel.rangeCount === 0 || sel.isCollapsed || sel.toString().trim().length === 0) {
            return hide();
        }

        // The selection must lie within the text of a single message
        var range = sel.getRangeAt(0);
        var start = containing_message(range.startContainer);
        if (!start || start !== containing_message(range.endContainer)) {
            return hide();
        }
        message = start;

        // Place the button just below the end of the selection, so that it does not
        // overlap the selection menu that mobile browsers display above it.
        var rects = range.getClientRects();
        var rect = rects.length > 0 ? rects[rects.length - 1] : range.getBoundingClientRect();
        button.show();
        var maxLeft = document.documentElement.clientWidth - button.outerWidth() - 5;
        button.css({
            top: rect.bottom + window.scrollY + 8,
            left: Math.max(5, Math.min(rect.right - button.outerWidth() / 2, maxLeft)) + window.scrollX
        });
    }

    function schedule() {
        clearTimeout(timer);
        timer = setTimeout(function () {
            if (!pointerDown) { update(); }
        }, 150);
    }

    $(document).on("selectionchange", function () {
        if (window.getSelection().isCollapsed) { hide(); }
        schedule();
    });
    $(document).on("mousedown", function (e) {
        if (!button.is(e.target) && !$.contains(button.get(0), e.target)) { pointerDown = true; }
    });
    $(document).on("mouseup", function () {
        pointerDown = false;
        schedule();
    });
    $(window).on("resize", schedule);

    // Keep the selection when the button is clicked
    button.on("mousedown", function (e) { e.preventDefault(); });
    button.on("click", function () {
        if (!message) { return; }
        var link = $(message).find("a[data-addquote]");
        $(message).closest(".board-message").addClass("message-quoted");
        board_add_quote(link.attr("data-messageid"), link.attr("data-addquote"), target);
        window.getSelection().removeAllRanges();
        hide();
    });
};


function preview_markup(url, source_text, target_element) {
    var text=source_text;

    $(target_element).html("<p class='text-center'><span class='fa-solid fa-spinner fa-spin'></span></p>");

    $.post(url, {content: text})
        .done(function(data) {
            target_element.html(data);
            refresh_embeds(target_element);
        })
        .fail(function(data) {
            target_element.html("<strong>Erreur lors du chargement de la prévisualisation.</strong>");
        });

};


function markup_proceed(tag, target) {
    // Get DOM element
    target = target.get()[0];

    // Get target's selection
    var sel_start = target.selectionStart;
    var sel_end = target.selectionEnd;
    var is_selected = (sel_end - sel_start > 0);

    // Get text
    var text = target.value;
    var text_before = text.substring(0, sel_start);
    var text_inside = text.substring(sel_start, sel_end);
    var text_after = text.substring(sel_end);

    // Set text
    var new_text = text_before;
    if (tag.before) { new_text = new_text + tag.before; }
    new_text = new_text + text_inside;
    if (tag.after) { new_text = new_text + tag.after; }
    new_text = new_text + text_after;
    target.value = new_text;

    // Set position
    var new_position;
    if (tag.cursor.position == 'before') {
        new_position = Math.max(0, sel_start + tag.cursor.offset);
    } else {
        new_position = Math.min(new_text.length, text_before.length + tag.before.length + text_inside.length + tag.after.length - tag.cursor.offset);
    }
    target.selectionStart = target.selectionEnd = new_position;
    target.focus();
};


function get_markup_toolbar(markup, target) {
    var html;
    var toolbar;
    var buttons;

    if (markup == BBCODE_name) {
        toolbar = [
            ['bold', 'underline', 'italic', 'strike'],
            ['color', 'font', 'size', 'align'],
            ['quote', 'spoiler', 'code'],
            ['url', 'img', 'embed'],
        ];
    } else if (markup == MARKDOWN_name) {
        toolbar = [
            ['h1', 'h2', 'h3'],
            ['bold', 'italic'],
            ['quote', 'code', 'list'],
            ['url', 'image', 'embed'],
        ];
    } else {
        return false;
    }

    function hide_if_compact(link, action) {
        // On small screens, only some buttons are displayed until the toolbar is expanded (see _markup.scss)
        if (!COMPACT_TOOLBAR[markup].includes(action)) {
            link.addClass("markup-toolbar-extra");
        }
    }

    function add_tooltip(link, text) {
        link.attr("data-bs-toggle", "tooltip");
        link.attr("data-bs-placement", "top");
        link.attr("title", text);
        bootstrap.Tooltip.getOrCreateInstance(link[0], {container: 'body'});
    }

    function get_button(target, markup, action) {
        var link = $('<a>', {"class": "btn btn-default"});
        link.on('click', {markup:markup, action:action, target:target}, function(e) {
            markup_proceed(MARKUP[e.data.markup][e.data.action], e.data.target);
        });
        hide_if_compact(link, action);
        add_tooltip(link, MARKUP[markup][action].desc+"\n"+MARKUP[markup][action].syntaxe);

        var span;
        if (MARKUP[markup][action].icon) {
            span = $('<span>', {"class": MARKUP[markup][action].icon});
        } else if (MARKUP[markup][action].label) {
            span = $('<span>', {text: MARKUP[markup][action].label});
        } else {
            span = $('<span>', {text: "?"});
        }
        link.append(span);

        return link;
    }

    function get_button_group(target, markup, group) {
        var i;
        inner_div = $("<div>", {"class":"btn-group btn-group-sm"});
        for (i=0; i<group.length; i++) {
            inner_div.append(get_button(target, markup, group[i]));
        }
        return inner_div;
    }

    html = $('<div>', {"class":"markup-toolbar btn-toolbar"});

    // Add buttons
    var i;
    for (i = 0; i < toolbar.length; i++) {
        html.append(get_button_group(target, markup, toolbar[i]));
    }


    // Add the emoji picker
    var div = $("<div>", {"class": "btn-group btn-group-sm"});
    var link = $("<a>", {"class": "btn btn-default markup-emoji-button"});
    hide_if_compact(link, 'smileys');
    add_tooltip(link, "Insérer un emoji");
    link.on('click', function() { toggle_emoji_picker(markup, target, $(this)); });
    link.append($("<span>", {"class": "fa-regular fa-face-smile"}));
    div.append(link);
    if (markup == BBCODE_name) {
        div.append(get_button(target, markup, 'sign'));
    }
    html.append(div);

    // Add preview
    var div = $("<div>", {"class": "btn-group btn-group-sm"});
    var link = $("<a>", {"class": "btn btn-default"});
    link.on('click', {target:target, markup:markup}, function(e) {
        // Get first preview div, if any
        var preview = e.data.target.next(".markup-preview").get(0);
        if (preview) {
            // Remove preview and display target
            $(preview).remove();
            e.data.target.removeClass("d-none");
        } else {
            // Hide target and add preview div
            var div = $("<div>", {"class": "markup-preview"});
            div.css('min-height', target.css("height"));
            div.css('max-height', target.css('height'));
            div.css('overflow', 'auto');
            e.data.target.addClass("d-none");
            e.data.target.after(div);
            preview_markup(MARKUP_URL.preview[e.data.markup], e.data.target.val(), div);
        }
    });
    link.append($("<span>", {"class": "fa-regular fa-eye"}));
    hide_if_compact(link, 'preview');
    add_tooltip(link, "Prévisualisation");
    div.append(link);

    html.append(div);


    // Add help button
    var div = $("<div>", {"class":"btn-group btn-group-sm"});
    var link = $("<a>", {"class": "btn btn-default"});
    link.attr("href", MARKUP_URL.help[markup])
    hide_if_compact(link, 'help');
    add_tooltip(link, "Aide sur "+markup)
    link.attr("target", "new");
    link.append($("<span>", {"class": "fa-solid fa-question"}));
    div.append(link);
    html.append(div);

    // Add the button that expands the toolbar, displayed on small screens only
    var div = $("<div>", {"class":"btn-group btn-group-sm markup-toolbar-toggle"});
    var toggle = $("<button>", {"type": "button", "class": "btn btn-default", "aria-expanded": "false",
        "aria-label": "Afficher tous les boutons"});
    toggle.append($("<span>", {"class": "fa-solid fa-chevron-right"}));
    toggle.on('click', function() {
        var toolbar = toggle.closest(".markup-toolbar").toggleClass("markup-toolbar-expanded").scrollLeft(0);
        var expanded = toolbar.hasClass("markup-toolbar-expanded");
        toggle.attr("aria-expanded", expanded);
        toggle.find("span").toggleClass("fa-chevron-right", !expanded).toggleClass("fa-chevron-left", expanded);
    });
    div.append(toggle);
    html.append(div);

    return html;
};


function attach_toolbar(target, markup_name) {
    if (markup_name == BBCODE_name) {
        // Handler for "open quote on double enter"
        var handler = function (event) {
            this.lastKeyWasEnter = bbcode_quote_handler(target, event, this.lastKeyWasEnter);
        };
        $(target).on('keyup', handler);
    } else if (markup_name == MARKDOWN_name) {
        // Nothing special
    } else {
        return false;
    }

    // Add toolbar
    target.before(get_markup_toolbar(markup_name, target));
};


// URLs of the emoji picker and of its data, given by the script tag
EMOJI_URL = {
    'picker': document.currentScript.dataset.emojiPicker,
    'data': document.currentScript.dataset.emojiData
};


function get_emoji_tag(text) {
    return {'before': '',
        'after': text,
        'cursor': { 'position': 'after', 'offset': 0}};
};


// Font Awesome icons of the categories, by group of emojis (-1: smileys of the site)
EMOJI_CATEGORY_ICONS = {
    '-1': 'f005',   // star
    '0': 'f118',    // face-smile
    '1': 'f256',    // hand
    '3': 'f1b0',    // paw
    '4': 'f2e7',    // utensils
    '5': 'f1b9',    // car
    '6': 'f1e3',    // futbol
    '7': 'f0eb',    // lightbulb
    '8': 'f004',    // heart
    '9': 'f024'     // flag
};

/* The component can only be customized with CSS variables (see _markup.scss). The other styles have to be added in its
shadow DOM, and rely on its internal structure: check them when emoji-picker-element is updated. */
EMOJI_PICKER_STYLE = [
    // The icons of the site, instead of emojis, for the categories
    ".nav-emoji { font-size: 0; border-radius: 8px; }",
    ".nav-emoji::before { font: 900 var(--category-emoji-size)/1 'Font Awesome 7 Free'; color: var(--lexpage-icon-color); }",
    ".nav-button[aria-selected=true] .nav-emoji::before { color: var(--lexpage-icon-active-color); }"
].concat(Object.keys(EMOJI_CATEGORY_ICONS).map(function (group) {
    return ".nav-button[data-group-id='" + group + "'] .nav-emoji::before { content: '\\" + EMOJI_CATEGORY_ICONS[group] + "'; }";
}), [
    ".pad-top, .search-row, .nav, .indicator-wrapper, .skintone-button-wrapper { background: var(--lexpage-header-background); }",
    "input.search { background: white; }",
    ".emoji, button.emoji { border-radius: 8px; }",
    // The icon of the category is enough: its name would take the place of a line of emojis
    ".category { display: none; }",
    ".tabpanel { padding-top: 4px; }",
    // The smileys of the site at their own size, as some of them contain a text
    ".emoji-menu[role=menu]:has(> .custom-emoji) { grid-template-columns: repeat(auto-fill, minmax(66px, 1fr)); justify-items: center; }",
    ".emoji-menu[role=menu] > .custom-emoji { width: 66px; height: 44px; }",
    ".emoji-menu[role=menu] > .custom-emoji::after { width: 100%; height: 100%; background-size: auto; }",
    // On large screens, the search and the categories are on the same line
    "@media (min-width: 768px) {",
    ".picker { display: grid; grid-template: auto auto auto 1fr auto / 40% 60%; }",
    ".picker > * { grid-column: 1 / -1; }",
    ".picker > .search-row { grid-area: 2 / 1; }",
    ".picker > .nav { grid-area: 2 / 2; padding: 0 var(--emoji-padding) var(--emoji-padding); }",
    ".picker > .indicator-wrapper { padding: 0 var(--emoji-padding) 0 calc(40% + var(--emoji-padding)); }",
    ".picker > .message, .picker > .tabpanel { grid-row: 4; }",
    "}",
    // On small screens, the most used emojis would only leave two lines to the others
    "@media (max-width: 767.98px) { .favorites { display: none; } }"
]).join("\n");


function get_emoji_picker(module, markup) {
    /* Return a new <emoji-picker>. The smileys of the site are only proposed in BBCode. */
    var options = {locale: "fr", dataSource: EMOJI_URL.data, i18n: module.i18n};
    if (markup == BBCODE_name) {
        options.i18n = Object.assign({}, module.i18n, {
            categories: Object.assign({}, module.i18n.categories, {custom: "Lexpage"})
        });
        options.customEmoji = SMILEY_LIST.map(function (name) {
            return {name: ":" + name + ":", shortcodes: [name], url: SMILEY_URL + name + ".gif", category: "Lexpage"};
        });
    }
    var picker = new module.default(options);
    picker.classList.add("light");  // Do not follow the dark mode of the system: the site has none

    $("<style>").text(EMOJI_PICKER_STYLE).appendTo(picker.shadowRoot);
    return picker;
};


function toggle_emoji_picker(markup, target, button) {
    /* Open the emoji picker above the toolbar of given target, or close it if it is open.
    The picker is only loaded the first time it is needed. */
    var toolbar = button.closest(".markup-toolbar");
    var popup = toolbar.prev(".emoji-popup");
    if (popup.length > 0) {
        popup.trigger("emoji:close");
        return;
    }

    var content = $("<div>", {"class": "emoji-popup-content"})
        .append("<p class='emoji-popup-message'><span class='fa-solid fa-spinner fa-spin'></span></p>");
    popup = $("<div>", {"class": "emoji-popup"}).append(content);
    toolbar.before(popup);

    // The tooltip of the button would be displayed over the picker
    var tooltip = bootstrap.Tooltip.getInstance(button[0]);
    tooltip.hide();
    tooltip.disable();

    function close() {
        document.removeEventListener("click", close_outside);
        document.removeEventListener("keydown", close_on_escape);
        popup.remove();
        tooltip.enable();
    }
    function close_outside(e) {
        if (!popup[0].contains(e.target) && !button[0].contains(e.target)) { close(); }
    }
    function close_on_escape(e) {
        if (e.key == "Escape") {
            close();
            target.trigger("focus");
        }
    }
    popup.on("emoji:close", close);
    document.addEventListener("click", close_outside);
    document.addEventListener("keydown", close_on_escape);

    import(EMOJI_URL.picker).then(function (module) {
        var picker = get_emoji_picker(module, markup);
        picker.addEventListener("emoji-click", function (e) {
            close();
            // Smileys have no unicode, and a space separates them from the following text
            markup_proceed(get_emoji_tag(e.detail.unicode || e.detail.name + " "), target);
        });
        content.empty().append(picker);
        content[0].scrollIntoView({block: "nearest"});
    }).catch(function (error) {
        console.log(error);
        content.find(".emoji-popup-message").text("Impossible de charger les emojis.");
    });
};


SMILEY_LIST = ['angel', 'angel2', 'angry', 'angry2', 'angry3', 'applause', 'approve', 'asleep', 'bad', 'bat', 'bawling', 'bawling2', 'bigsmile', 'bigsmile2', 'blind', 'blush', 'boolay', 'brave', 'broken', 'bunny', 'clown', 'confused', 'dark', 'devil', 'disgust', 'door', 'door2', 'evil', 'fail', 'frightened', 'fuck', 'fuckbroken', 'fucklaugh', 'fucktongue', 'heart', 'hello', 'help', 'innocent', 'innocent2', 'innocent3', 'jap', 'juggler', 'kc', 'kc2', 'kiss', 'kiss2', 'kiss3', 'kiss4', 'kiss5', 'lol', 'lol2', 'love', 'mad', 'mad2', 'mad3', 'masturbator', 'metal', 'moaner', 'mocker', 'no', 'odd', 'old', 'old2', 'pirate', 'pompomgirl', 'poppet', 'puke', 'quiet', 'reproving', 'sad', 'sad2', 'satisfy', 'sex', 'showoff', 'showoff2', 'slave', 'smile', 'stupid', 'surprised', 'tired', 'tongue', 'tongue2', 'tongue3', 'up', 'upset', 'wall', 'wink', 'yes', 'yes2', 'yes3', 'yes4', 'yum'];


SMILEY_URL = "/static/images/smiley/";

BBCODE_name = "bbcode";
MARKDOWN_name = 'markdown';

// Buttons that are always displayed on small screens
COMPACT_TOOLBAR = {
    'bbcode': ['bold', 'italic', 'quote', 'spoiler', 'smileys', 'preview'],
    'markdown': ['bold', 'italic', 'url', 'smileys', 'preview']
};

MARKUP_URL = {
    'preview': {
        'bbcode': "/markup/bbcode/preview/",
        'markdown': "/markup/markdown/preview/"
    },
    'help': {
        'bbcode': "/markup/bbcode/",
        'markdown': "/markup/markdown/"
    }
}

MARKUP =  {
    'bbcode': {
        'bold': {
            'desc': 'Mettre en gras',
            'syntaxe': '[b]texte[/b]',
            'icon': 'fa-solid fa-bold',
            'before': '[b]',
            'after': '[/b]',
            'cursor': {
                'position': 'after',
                'offset': 4
            }
        },
        'underline': {
            'desc': 'Souligner',
            'syntaxe': '[u]texte[/u]',
            'icon': 'fa-solid fa-underline',
            'before': '[u]',
            'after': '[/u]',
            'cursor': {
                'position': 'after',
                'offset': 4
            }
        },
        'italic': {
            'desc': 'Mettre en italique',
            'syntaxe': '[i]texte[/i]',
            'icon': 'fa-solid fa-italic',
            'before': '[i]',
            'after': '[/i]',
            'cursor': {
                'position': 'after',
                'offset': 4
            }
        },
        'strike': {
            'desc': 'Barrer',
            'syntaxe': '[strike]texte[/strike]',
            'icon': 'fa-solid fa-strikethrough',
            'before': '[strike]',
            'after': '[/strike]',
            'cursor': {
                'position': 'after',
                'offset': 9
            }
        },
        'color': {
            'desc': 'Mettre en couleur',
            'syntaxe': '[color=red]texte[/color]',
            'icon': 'fa-solid fa-flask',
            'before': '[color=]',
            'after': '[/color]',
            'cursor': {
                'position': 'before',
                'offset': 7
            }
        },
        'font': {
            'desc': 'Changer la police',
            'syntaxe': '[font=Helvetica]texte[/font]',
            'icon' : 'fa-solid fa-font',
            'before': '[font=]',
            'after': '[/font]',
            'cursor': {
                'position': 'before',
                'offset': 6
            }
        },
        'size': {
            'desc': 'Changer la taille',
            'syntaxe': '[size=12pt]texte[/size]',
            'icon': 'fa-solid fa-text-height',
            'before': '[size=]',
            'after': '[/size]',
            'cursor': {
                'position': 'before',
                'offset': 6
            }
        },
        'align': {
            'desc': 'Changer l\'alignement',
            'syntaxe': '[align=center]texte[/align]',
            'icon': 'fa-solid fa-align-center',
            'before': '[align=]',
            'after': '[/align]',
            'cursor': {
                'position': 'before',
                'offset': 7
            }
        },
        'url': {
            'desc': 'Lien',
            'syntaxe': '[url]http://[/url] ou [url=http://]texte[/url]',
            'icon': 'fa-solid fa-link',
            'before': '[url]',
            'after': '[/url]',
            'cursor': {
                'position': 'after',
                'offset': 6
            }
        },
        'img': {
            'desc': 'Insérer une image',
            'syntaxe': '[img]http://[/img]',
            'icon': 'fa-regular fa-image',
            'before': '[img]',
            'after': '[/img]',
            'cursor': {
                'position': 'after',
                'offset': 6
            }
        },
        'embed': {
            'desc': 'Intégrer un contenu',
            'syntaxe': '[embed]http://[/embed]',
            'icon': 'fa-solid fa-video',
            'before': '[embed]',
            'after': '[/embed]',
            'cursor': {
                'position': 'after',
                'offset': 8
            }
        },
        'sign': {
            'desc': 'Panneau smiley',
            'syntaxe': '[sign=smiley]texte[/sign]',
            'icon': 'fa-regular fa-comment',
            'before': '[sign=]',
            'after': '[/sign]',
            'cursor': {
                'position': 'before',
                'offset': 6
            }
        },
        'spoiler': {
            'desc': 'Masquer le texte',
            'syntaxe': '[spoiler]texte[/spoiler]',
            'icon': 'fa-solid fa-eraser',
            'before': '[spoiler]',
            'after': '[/spoiler]',
            'cursor': {
                'position': 'after',
                'offset': 10
            }
        },
        'code': {
            'desc': 'Code',
            'syntaxe': '[code]texte[/code]',
            'icon': 'fa-solid fa-code',
            'before': '[code]',
            'after': '[/code]',
            'cursor': {
                'position': 'after',
                'offset': 7
            }
        },
        'quote': {
            'desc': 'Citation',
            'syntaxe': '[quote]texte[/quote] ou [quote=auteur]texte[/quote]',
            'icon': 'fa-solid fa-quote-right',
            'before': '[quote]',
            'after': '[/quote]',
            'cursor': {
                'position': 'after',
                'offset': 8
            }
        },
    },
    'markdown': {
        'h1': {
            'desc': 'Titre 1',
            'syntaxe': '# Titre',
            'label': 'H1',
            'before': '# ',
            'after': '',
            'cursor': {
                'position': 'after',
                'offset': 0
            }
        },
        'h2': {
            'desc': 'Titre 2',
            'syntaxe': '## Titre',
            'label': 'H2',
            'before': '## ',
            'after': '',
            'cursor': {
                'position': 'after',
                'offset': 0
            }
        },
        'h3': {
            'desc': 'Titre 3',
            'syntaxe': '### Titre',
            'label': 'H3',
            'before': '### ',
            'after': '',
            'cursor': {
                'position': 'after',
                'offset': 0
            }
        },
        'bold': {
            'desc': 'Mettre en gras',
            'syntaxe': '**texte**',
            'icon': 'fa-solid fa-bold',
            'before': '**',
            'after': '**',
            'cursor': {
                'position': 'after',
                'offset': 2
            }
        },
        'italic': {
            'desc': 'Mettre en italique',
            'syntaxe': '*texte*',
            'icon': 'fa-solid fa-italic',
            'before': '*',
            'after': '*',
            'cursor': {
                'position': 'after',
                'offset': 1
            }
        },
        'image': {
            'desc': 'Insérer une image',
            'syntaxe': '![texte](http://)',
            'icon': 'fa-regular fa-image',
            'before': '![](',
            'after': ')',
            'cursor': {
                'position': 'before',
                'offset': 2
            }
        },
        'url': {
            'desc': 'Insérer un lien',
            'syntaxe': '[texte](http://), ou simplement http://',
            'icon': 'fa-solid fa-link',
            'before': '[',
            'after': ']()',
            'cursor': {
                'position': 'after',
                'offset': 1
            }
        },
        'embed': {
            'desc': 'Intégrer un contenu',
            'syntaxe': '[!embed](http://)',
            'icon': 'fa-solid fa-video',
            'before': '[!embed](',
            'after': ')',
            'cursor': {
                'position': 'after',
                'offset': 1
            }
        },
        'quote': {
            'desc': 'Citation',
            'syntaxe': '> ligne',
            'icon': 'fa-solid fa-comment',
            'before': '> ',
            'after': '',
            'cursor': {
                'position': 'after',
                'offset': 0
            }
        },
        'code': {
            'desc': 'Code',
            'syntaxe': '`code`, ou placer ``` sur les lignes adjacentes',
            'icon': 'fa-solid fa-code',
            'before': '```\n',
            'after': '\n```',
            'cursor': {
                'position': 'after',
                'offset': 4
            }
        },
        'list': {
            'desc': 'Liste',
            'syntaxe': 'Préfixer la ligne par -',
            'icon': 'fa-solid fa-list',
            'before': ' - ',
            'after': '',
            'cursor': {
                'position': 'after',
                'offset': 0
            }
        }
    }
};