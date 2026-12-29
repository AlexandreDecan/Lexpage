function Minichat(username, last_visit, container_selector, form_selector, content_url) {
    "use strict";

    this.timer_delay = (username && username != "") ? 10 : 30;
    this.split_delay = 5 * 60;
    this.timeout_id = null;
    this.last_hash = null;
    this.is_sending = false;

    this.username = username;
    this.read_date = last_visit;

    this.content_url = content_url;
    this.template = "minichat/latests.html"

    this.container_selector = container_selector;
    this.form_selector = form_selector;

    this._button_selector = null;
    this._input_text_selector = null;
    this._remaining_chars_selector = null;
    this._backdrop_selector = null;
    this._error_selector = null;
    this._split_tooltip = "Votre message sera scindé ici.";

    this.init = function() {
        var _this = this;

        _this._button_selector = _this.form_selector + " button[type='submit']";
        _this._input_text_selector = _this.form_selector + " textarea";
        _this._remaining_chars_selector = _this.form_selector + " .minichat-remainingChars";
        _this._backdrop_selector = _this.form_selector + " .minichat-input-backdrop";
        _this._error_selector = _this.form_selector + " .minichat-error";

        $(_this._button_selector).on('click', function(e) {
            e.preventDefault();
            _this.post_message();
        });


        $(_this._input_text_selector).on('keydown', function(e) {
            if (e.which != 13 || (e.originalEvent && e.originalEvent.isComposing)) return;

            // Enter never inserts a newline (messages are single-line)...
            var already_handled = e.isDefaultPrevented();
            e.preventDefault();

            // ... and submits the message, unless it selects a mention in the menu of Tribute.js
            var tribute = this.tribute;
            var items = tribute && tribute.current ? tribute.current.filteredItems : null;
            var selecting_mention = already_handled || (tribute && tribute.isActive && items && items.length > 0);
            if (!selecting_mention) {
                $(_this._button_selector).trigger('click');
            }
        });
        $(_this._input_text_selector).on('input change', function() { _this.update_input(); });
        // Not on "change", which also occurs when the field is left after a failure
        $(_this._input_text_selector).on('input', function() {
            if (!_this.is_sending) _this.show_state('fa-paper-plane');
        });
        $(window).on('resize', function() { _this.update_input(); });
        _this.update_input();

        _this.refresh();
    };


    this.group_messages = function(messages) {
        var _this = this;

        // Group by date, keeping the order of the messages
        var date_groups = new Map();
        messages.forEach(function (e) {
            var date = dayjs(e.date).format("YYYY-MM-DD");
            if (!date_groups.has(date))
                date_groups.set(date, []);
            date_groups.get(date).push(e);
        });

        // Group by author inside each groups
        return Array.from(date_groups, function (entry) {
            var date = entry[0], messages = entry[1];
            var last_message = null;
            var groups = [];
            var group;
            for (var i = 0; i < messages.length; i++) {
                var message = messages[i];

                if (!last_message || (last_message.user.username != message.user.username) ||
                    (dayjs(last_message.date).diff(dayjs(message.date), 'seconds') >= app_minichat.split_delay)) {
                    if (group)
                        groups.push(group);
                    group = {'user': message.user, 'messages': []};
                }

                last_message = message;
                group.messages.push(message);
            }
            groups.push(group);
            return {'date': date, 'groups': groups};
        });
    };

    this.stop_timer = function() {
        var _this = this;

        if (_this.timeout_id) {
            clearTimeout(_this.timeout_id);
            _this.timeout_id = null;
        }
    };

    this.start_timer = function() {
        var _this = this;

        _this.stop_timer();
        _this.timeout_id = setTimeout(function() { _this.refresh(); }, _this.timer_delay * 1000);
    };

    this.reset = function() {
        var _this = this;

        _this.start_timer();
        _this.last_hash = null;
        _this.refresh_content_with([]);
        _this.update_input();
    };

    this.refresh_content_with = function(data) {
        var _this = this;

        var messages = _this.group_messages(data);

            var context = {dates: messages, 'current_username': _this.username, 'read_date': _this.read_date};
            $(_this.container_selector).html(nunjucks.render(_this.template, context));
            replace_invalid_avatar($(_this.container_selector));
            activate_tooltips($(_this.container_selector));
    };

    this.refresh = function () {
        var _this = this;

        // Prevent race condition
        _this.stop_timer();

        $.get(_this.content_url + "?hash=" + _this.last_hash).done(function (data, textStatus, xhr) {
            if (data && (!_this.last_hash || _this.last_hash != data.hash)) {
                _this.last_hash = data.hash;
                _this.refresh_content_with(data.results)
            }
            _this.start_timer();
        }).fail(function (data, textStatus) {
            // contrib_message('danger', 'Une erreur est survenue pendant le chargement du minichat. Veuillez rafraichir la page.');
            console.log(data);
            console.log(textStatus);
            _this.start_timer();
        });
    };

    this.show_state = function (icon, error) {
        /* Display given icon in the button, and given error (or none) below the field. The previous icon is removed:
        with several ones, the order of the rules of Font Awesome decides which one is displayed. */
        var _this = this;

        $(_this._button_selector).find('span').attr('class', 'fa-solid ' + icon);
        $(_this._error_selector).text(error || "");
    };

    this.post_message = function () {
        var _this = this;

        // Prevent the message from being sent twice
        if (_this.is_sending) return;
        _this.is_sending = true;
        _this.show_state('fa-spinner fa-spin');

        // Prevent race condition
        _this.stop_timer();

        $.post($(_this.form_selector).attr("action"), $(_this.form_selector).serialize()).done(function(data) {
            if (data.substituted) {
                contrib_message("info", "Votre dernier message est devenu \"<em>"+ data.substituted.text +"</em>\".");
            } else if (data.anchors.length > 0) {
                var beautified_users;
                if (data.anchors.length > 1) {
                    var users = data.anchors.join(', à ');
                    var comma = users.lastIndexOf(', à ');
                    beautified_users = users.substr(0, comma) + ' et' + users.substr(comma+1)
                } else {
                    beautified_users = data.anchors[0];
                }
                contrib_message("info", "Une notification a été envoyée à " + beautified_users + ".")
            }
            _this.is_sending = false;
            _this.show_state('fa-paper-plane');
            $(_this._input_text_selector).val("");
            _this.update_input();
            _this.refresh();
        }).fail(function(data, textStatus) {
            _this.is_sending = false;
            var error;
            if (data.status === 0) {
                error = "Message non envoyé. Vérifiez votre connexion et réessayez.";
            } else if (data.status === 403) {
                error = "Vous êtes déconnecté. Rechargez la page pour vous identifier.";
            } else {
                // The API returns either {field: [errors]}, [errors] or {detail: error}
                error = $.map(data.responseJSON || [], function (e) { return e; }).join(' ')
                    || "Erreur lors de l'envoi du message, veuillez contacter le webmaster.";
            }
            _this.show_state('fa-triangle-exclamation', error);
            console.log(data);
            console.log(data.responseText);
            _this.refresh();
        });
    };

    this.split_positions = function (text, limit) {
        // Return the positions (in code points) where given text will be split by the server.
        // Must be kept in sync with minichat.models.split_text.
        var chars = Array.from(text);
        var start = 0, end = chars.length;
        var positions = [];

        // Leading and trailing whitespaces are removed by the server
        while (start < end && /\s/.test(chars[start])) start++;
        while (end > start && /\s/.test(chars[end - 1])) end--;

        while (end - start > limit) {
            var cut = -1;
            for (var i = start + limit; i > start; i--) {
                if (chars[i] == " ") { cut = i; break; }
            }
            if (cut > 0) {
                // Mark the split right after the last kept character
                var mark = cut;
                while (mark > start && chars[mark - 1] == " ") mark--;
                positions.push(mark);
                start = cut + 1;
            } else {
                positions.push(start + limit);
                start = start + limit;
            }
            while (start < end && chars[start] == " ") start++;
        }
        return positions;
    };

    this.update_input = function () {
        var _this = this;

        var $input = $(_this._input_text_selector);
        var input = $input[0];
        if (!input) return;

        // Messages are single-line (e.g., pasted text)
        if (/[\r\n]/.test(input.value)) {
            var caret = input.selectionStart;
            input.value = input.value.replace(/\r\n|\r|\n/g, " ");
            input.setSelectionRange(caret, caret);
        }

        _this.update_height();
        _this.update_split_marks();
        _this.update_chars_count();
    };

    this.update_height = function () {
        var _this = this;

        var input = $(_this._input_text_selector)[0];
        var style = window.getComputedStyle(input);
        input.style.height = "";
        // An empty textarea keeps the height given by the CSS (one line): Firefox includes the placeholder in
        // scrollHeight, so a narrow textarea would otherwise grow to fit the wrapped placeholder, and to a
        // height that differs by 1px between page load and later updates.
        if (input.value === "") return;
        input.style.height = "auto";
        input.style.height = (input.scrollHeight + parseFloat(style.borderTopWidth) + parseFloat(style.borderBottomWidth)) + "px";
    };

    this.update_split_marks = function () {
        var _this = this;

        var $input = $(_this._input_text_selector);
        var $backdrop = $(_this._backdrop_selector);
        if ($backdrop.length == 0) return;

        $backdrop.find(".minichat-split").each(function () {
            var tooltip = bootstrap.Tooltip.getInstance(this);
            if (tooltip) tooltip.dispose();
        });
        $backdrop.empty();

        var limit = parseInt($input.data("split-length"), 10);
        var chars = Array.from($input.val());
        var positions = limit ? _this.split_positions($input.val(), limit) : [];
        if (positions.length == 0) return;

        // The backdrop must render the text exactly as the textarea does
        var style = window.getComputedStyle($input[0]);
        ["fontFamily", "fontSize", "fontWeight", "fontStyle", "lineHeight", "letterSpacing", "wordSpacing",
         "textIndent", "textTransform", "paddingTop", "paddingRight", "paddingBottom", "paddingLeft",
         "borderTopWidth", "borderRightWidth", "borderBottomWidth", "borderLeftWidth", "boxSizing"
        ].forEach(function (property) { $backdrop[0].style[property] = style[property]; });

        var last = 0;
        positions.forEach(function (position) {
            $backdrop.append(document.createTextNode(chars.slice(last, position).join("")));
            $("<span>", {"class": "minichat-split", "data-bs-toggle": "tooltip", "title": _this._split_tooltip}).appendTo($backdrop);
            last = position;
        });
        $backdrop.append(document.createTextNode(chars.slice(last).join("")));
        activate_tooltips($backdrop);
    };

    this.update_chars_count = function () {
        var _this = this;

        var remaining = $(_this._input_text_selector).attr("maxlength") - $(_this._input_text_selector).val().length;
        var plural;
        if (remaining > 1) plural = "s"; else plural = "";

        $(_this._input_text_selector).parent().toggleClass("has-warning", remaining == 0);
        $(_this._remaining_chars_selector).text(remaining + "  caractère"+plural+" restant"+plural);
    };
}

