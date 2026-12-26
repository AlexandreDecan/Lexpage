/*
 * Emoji picker of the markup toolbars (see markup.js and lexpage/_emoji-picker.scss).
 *
 * The interface is ours. The emojis, their French names, the search, the preferred skin tone and the most used emojis
 * come from the Database of emoji-picker-element, whose API is public and documented.
 */

// URLs of the database and of the emojis, given by the script tag
EMOJI_URL = {
    'database': document.currentScript.dataset.emojiDatabase,
    'data': document.currentScript.dataset.emojiData
};

// Categories: group of the database, Font Awesome icon and name. The smileys of the site are not a group.
SMILEY_CATEGORY = {group: 'smileys', icon: 'fa-star', label: 'Lexpage'};
EMOJI_CATEGORIES = [
    {group: 0, icon: 'fa-face-smile', label: 'Émoticônes'},
    {group: 1, icon: 'fa-hand', label: 'Corps et métiers'},
    {group: 3, icon: 'fa-paw', label: 'Animaux et nature'},
    {group: 4, icon: 'fa-utensils', label: 'Nourriture et boissons'},
    {group: 5, icon: 'fa-car', label: 'Voyages et lieux'},
    {group: 6, icon: 'fa-futbol', label: 'Activités'},
    {group: 7, icon: 'fa-lightbulb', label: 'Objets'},
    {group: 8, icon: 'fa-heart', label: 'Symboles'},
    {group: 9, icon: 'fa-flag', label: 'Drapeaux'}
];

SKIN_TONES = [
    {emoji: '🖐️', label: 'Par défaut'},
    {emoji: '🖐🏻', label: 'Clair'},
    {emoji: '🖐🏼', label: 'Moyennement clair'},
    {emoji: '🖐🏽', label: 'Moyen'},
    {emoji: '🖐🏾', label: 'Moyennement sombre'},
    {emoji: '🖐🏿', label: 'Sombre'}
];

// Displayed after the most used emojis of the user, as long as there are not enough of them. In BBCode, these are the
// most used ones in the recent threads of the site (December 2026), and their closest emojis in Markdown.
DEFAULT_FREQUENT_EMOJIS = {
    'bbcode': [':bigsmile:', ':smile:', ':broken:', ':bigsmile2:', ':wink:', ':tongue:', ':fucklaugh:', ':pompomgirl:',
        ':frightened:', ':bawling2:', '❤️', '👍'],
    'markdown': ['😁', '🙂', '😉', '😜', '😂', '🥳', '😱', '😭', '❤️', '👍']
};
MAX_FREQUENT_EMOJIS = 20;


////////////////////////////////////////////// Emojis that the browser can display

function get_emoji_context() {
    if (!get_emoji_context.context) {
        var canvas = document.createElement("canvas");
        canvas.width = canvas.height = 20;
        var context = canvas.getContext("2d", {willReadFrequently: true});
        context.textBaseline = "top";
        context.font = "16px 'Apple Color Emoji', 'Segoe UI Emoji', 'Noto Color Emoji', sans-serif";
        get_emoji_context.context = context;
    }
    return get_emoji_context.context;
};


function has_color(text) {
    /* A colored emoji ignores the color of the text, unlike the glyphs that replace the missing ones. */
    var context = get_emoji_context();
    var pixels = ["#000", "#f00"].map(function (color) {
        context.clearRect(0, 0, 20, 20);
        context.fillStyle = color;
        context.fillText(text, 0, 0);
        return context.getImageData(0, 0, 20, 20).data.join();
    });
    return pixels[0] === pixels[1] && /[1-9]/.test(pixels[0]);
};


function is_emoji_supported(emoji) {
    /* Whether the browser has given emoji of the database. The result is the same for all the emojis of a version. */
    var cache = is_emoji_supported.cache = is_emoji_supported.cache || {};
    function cached(key, test) {
        if (!(key in cache)) { cache[key] = test(); }
        return cache[key];
    }

    // Some browsers prevent the canvas from being read: display everything
    if (!cached("canvas", function () { return has_color("😀"); })) { return true; }
    // Windows has no flags of countries: they are displayed as two letters
    if (/^[\u{1F1E6}-\u{1F1FF}]{2}$/u.test(emoji.unicode)) {
        return cached("flags", function () { return has_color("🇫🇷"); });
    }
    // Sequences: several emojis are displayed when the sequence is not supported
    if (emoji.unicode.includes("\u200D")) {
        var context = get_emoji_context();
        return context.measureText(emoji.unicode).width < 1.8 * context.measureText("😀").width;
    }
    return emoji.version < 12 || cached(emoji.version, function () { return has_color(emoji.unicode); });
};


////////////////////////////////////////////// Database

function get_smileys() {
    /* Return the smileys of the site, as custom emojis of the database. */
    return SMILEY_LIST.map(function (name) {
        return {name: ":" + name + ":", shortcodes: [name], url: SMILEY_URL + name + ".gif"};
    });
};


function get_emoji_database(markup) {
    /* Return a promise of the database. It is loaded the first time it is needed, and shared by all the pickers.
    The smileys of the site are only proposed in BBCode. */
    if (!get_emoji_database.promise) {
        get_emoji_database.promise = import(EMOJI_URL.database).then(function (module) {
            return new module.default({locale: "fr", dataSource: EMOJI_URL.data});
        });
        // Try again the next time
        get_emoji_database.promise.catch(function () { get_emoji_database.promise = null; });
    }
    return get_emoji_database.promise.then(function (database) {
        database.customEmoji = markup == BBCODE_name ? get_smileys() : [];
        return database.ready().then(function () { return database; });
    });
};


function get_frequent_emojis(database, markup) {
    /* Return a promise of the most used emojis of the user, followed by the default ones. */
    var defaults = DEFAULT_FREQUENT_EMOJIS[markup].map(function (key) { return database.getEmojiByUnicodeOrName(key); });
    return Promise.all([database.getTopFavoriteEmoji(MAX_FREQUENT_EMOJIS), Promise.all(defaults)]).then(function (lists) {
        var keys = [];
        return lists[0].concat(lists[1]).filter(function (emoji) {
            var key = emoji && (emoji.unicode || emoji.name);
            if (!key || keys.includes(key)) { return false; }
            keys.push(key);
            return true;
        }).slice(0, MAX_FREQUENT_EMOJIS);
    });
};


////////////////////////////////////////////// Interface

function get_emoji_picker(database, markup, on_select) {
    /* Return the element of a new picker. on_select is called with the text of the selected emoji. */
    var tone = 0;
    var category = null;
    var request = 0;  // the last one, as the results of the previous ones may come after

    var search = $("<input>", {"type": "search", "class": "form-control emoji-search", "placeholder": "Rechercher",
        "aria-label": "Rechercher un emoji", "autocomplete": "off"});
    var tone_button = $("<button>", {"type": "button", "class": "emoji-tone", "aria-expanded": "false"});
    var tones = $("<div>", {"class": "emoji-tones", "role": "group", "aria-label": "Couleurs de peau"}).hide();
    var tabs = $("<div>", {"class": "emoji-tabs", "role": "tablist", "aria-label": "Catégories"});
    var list = $("<div>", {"class": "emoji-list", "role": "tabpanel"});
    var frequent = $("<div>", {"class": "emoji-frequent", "role": "group", "aria-label": "Emojis fréquents"});
    var picker = $("<div>", {"class": "emoji-picker"}).append(
        $("<div>", {"class": "emoji-header"}).append(
            $("<div>", {"class": "emoji-search-row"}).append(search, tone_button, tones), tabs
        ), list, frequent
    );

    function get_text(emoji) {
        var skin = tone > 0 && (emoji.skins || []).find(function (skin) { return skin.tone == tone; });
        return skin ? skin.unicode : emoji.unicode;
    }

    function get_button(emoji) {
        var button = $("<button>", {"type": "button", "class": "emoji"});
        if (emoji.url) {
            var name = emoji.shortcodes[0];
            button.addClass("emoji-smiley").attr("title", name)
                .append($("<img>", {"src": emoji.url, "alt": name, "loading": "lazy"}));
        } else {
            button.attr({"title": emoji.annotation, "aria-label": emoji.annotation}).text(get_text(emoji));
        }
        return button.on("click", function () {
            // Smileys are followed by a space, which separates them from the following text
            on_select(emoji.url ? emoji.name + " " : get_text(emoji));
            database.incrementFavoriteEmojiCount(emoji.unicode || emoji.name);
        });
    }

    function display(container, emojis) {
        container.empty().append(emojis.filter(function (emoji) {
            return emoji.url || is_emoji_supported(emoji);
        }).map(get_button));
        // Only one emoji can be reached with the tab key, then the others with the arrows
        container.children("button").attr("tabindex", -1).first().attr("tabindex", 0);
    }

    function load(promise, empty_message) {
        var current = ++request;
        promise.then(function (emojis) {
            if (current != request) { return; }
            display(list, emojis);
            list.scrollTop(0);
            if (list.children().length == 0) {
                list.append($("<p>", {"class": "emoji-popup-message", "role": "status", "text": empty_message}));
            }
        });
    }

    function select_category(new_category) {
        category = new_category;
        search.val("");
        tabs.children().each(function () {
            var selected = $(this).data("category") == category;
            $(this).attr({"aria-selected": selected, "tabindex": selected ? 0 : -1});
        });
        list.attr("aria-label", category.label);
        load(category == SMILEY_CATEGORY ? Promise.resolve(get_smileys()) : database.getEmojiByGroup(category.group));
    }

    function display_frequent() {
        get_frequent_emojis(database, markup).then(function (emojis) {
            display(frequent, emojis);
            // Only one line
            var buttons = frequent.children();
            buttons.filter(function () { return this.offsetTop > buttons[0].offsetTop; }).remove();
        });
    }

    function set_tone(new_tone) {
        tone = new_tone;
        var label = "Choisir une couleur de peau (" + SKIN_TONES[tone].label.toLowerCase() + ")";
        tone_button.text(SKIN_TONES[tone].emoji).attr({"title": label, "aria-label": label});
    }

    function toggle_tones(visible) {
        tones.toggle(visible);
        tone_button.attr("aria-expanded", visible);
    }

    // Categories
    (markup == BBCODE_name ? [SMILEY_CATEGORY] : []).concat(EMOJI_CATEGORIES).forEach(function (item) {
        $("<button>", {"type": "button", "role": "tab", "title": item.label, "aria-label": item.label,
            "data-group": item.group})
            .data("category", item)
            .append($("<span>", {"class": "fa-solid " + item.icon}))
            .on("click", function () { select_category(item); })
            .appendTo(tabs);
    });

    // Skin tones
    SKIN_TONES.forEach(function (item, index) {
        $("<button>", {"type": "button", "class": "emoji", "title": item.label, "aria-label": item.label, "text": item.emoji})
            .on("click", function () {
                database.setPreferredSkinTone(index);
                set_tone(index);
                toggle_tones(false);
                tone_button.trigger("focus");
                search.val() ? search.trigger("input") : select_category(category);
                display_frequent();
            })
            .appendTo(tones);
    });
    tone_button.on("click", function () { toggle_tones(!tones.is(":visible")); });

    // Search, from two characters
    search.on("input", function () {
        var query = search.val().trim();
        if (query.length < 2) {
            if (query.length == 0) { select_category(category); }
            return;
        }
        tabs.children().attr("aria-selected", false);
        list.attr("aria-label", "Résultats");
        load(database.getEmojiBySearchQuery(query), "Aucun emoji trouvé.");
    });
    search.on("keydown", function (e) {
        if (e.key == "Enter") {
            e.preventDefault();  // do not send the form
            if (search.val().trim().length >= 2) { list.children("button").first().trigger("click"); }
        } else if (e.key == "ArrowDown") {
            e.preventDefault();
            list.children("button").first().trigger("focus");
        }
    });

    // Arrows, in the categories and in the emojis
    tabs.add(list).add(frequent).on("keydown", "button", function (e) {
        var buttons = $(this).siblings("button").addBack();
        var index = buttons.index(this);
        var columns = buttons.filter(function () { return this.offsetTop == buttons[0].offsetTop; }).length;
        var moves = {"ArrowLeft": -1, "ArrowRight": 1, "ArrowUp": -columns, "ArrowDown": columns};
        if (!(e.key in moves)) { return; }
        e.preventDefault();
        var next = buttons.get(index + moves[e.key]);
        if (index + moves[e.key] < 0 || !next) {
            if (e.key == "ArrowUp") { search.trigger("focus"); }
            return;
        }
        buttons.attr("tabindex", -1);
        $(next).attr("tabindex", 0).trigger("focus");
        if ($(this).parent().is(tabs)) { $(next).trigger("click"); }
    });

    set_tone(0);
    database.getPreferredSkinTone().then(function (preferred) {
        set_tone(preferred);
        select_category(tabs.children().first().data("category"));
        display_frequent();
    });
    return picker;
};


function toggle_emoji_picker(markup, target, button) {
    /* Open the emoji picker above the toolbar of given target, or close it if it is open. */
    var toolbar = button.closest(".markup-toolbar");
    var popup = toolbar.prev(".emoji-popup");
    if (popup.length > 0) {
        popup.trigger("emoji:close");
        return;
    }

    var content = $("<div>", {"class": "emoji-popup-content", "role": "dialog", "aria-label": "Choisir un emoji"})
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
        // The path contains the popup even if the element that was clicked has been replaced since
        var path = e.composedPath();
        if (!path.includes(popup[0]) && !path.includes(button[0])) { close(); }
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

    get_emoji_database(markup).then(function (database) {
        content.empty().append(get_emoji_picker(database, markup, function (text) {
            close();
            markup_proceed({'before': '', 'after': text, 'cursor': {'position': 'after', 'offset': 0}}, target);
        }));
        content[0].scrollIntoView({block: "nearest"});
    }).catch(function (error) {
        console.log(error);
        content.find(".emoji-popup-message").text("Impossible de charger les emojis.");
    });
};
