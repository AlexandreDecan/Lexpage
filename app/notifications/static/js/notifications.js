function Notifications(container, url) {
    "use strict";

    this.timer_delay = 10;
    this.timeout_id = null;
    this.last_hash = null;

    this.content_url = url;
    this.bell_template = "notifications/bell.html";
    this.list_template = "notifications/notifications.html";

    this.container_selector = container;
    this.vanilla_title = document.title.replace(/\((\d+)\)/g,'⟨$1⟩'); // Mind "⟨" != "(";

    this.init = function() {
        var _this = this;

        var container = $(_this.container_selector);

        // The first click on a delete button asks for a second one, until something else is clicked or focused
        function cancel_confirmation() {
            container.find('.confirm').removeClass('confirm');
        }

        container.on('click', 'button[data-url]', function () {
            var notification = $(this).closest('.notification');
            if ($(this).is('.notification_dismiss') && !notification.is('.confirm')) {
                cancel_confirmation();
                notification.addClass('confirm');
            } else {
                _this.send($(this));
            }
        });

        container.on('click', function (e) {
            if (!$(e.target).closest('.notification_dismiss').length) {
                cancel_confirmation();
            }
        }).on('focusout hidden.bs.dropdown', cancel_confirmation).on('mouseleave', function () {
            container.find('.notification_list').css('min-height', '');
            cancel_confirmation();
        });

        _this.refresh();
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

    this.reset = function () {
        var _this = this;

        _this.start_timer();
        _this.last_hash = null;
        _this.refresh_content_with({data: null});
    };

    this.refresh_content_with = function (content) {
        var _this = this;

        var container = $(_this.container_selector);
        var data = content.data || [];
        var unread = data.filter(function (notification) { return !notification.is_read; }).length;

        var toggle = container.find('#notifications_toggle');
        var list = container.find('.notification_list');

        // The elements are replaced: keep the focus, the scrolling, and the height of a list that is only open because
        // the pointer is over it. If the list became shorter, the pointer could end up outside of it, which closes it.
        var focused = list.find(':focus').attr('id');
        var scroll = list.find('.notification_items').scrollTop();
        var hovered = container.is(':hover') && !toggle.is('.show');
        list.css('min-height', hovered ? list.outerHeight() : '');

        toggle.html(nunjucks.render(_this.bell_template, {unread: unread}))
            .attr('aria-label', "Notifications (" + unread + " non lue" + (unread > 1 ? "s" : "") + ")")
            .toggleClass('d-none', !data.length);
        list.html(nunjucks.render(_this.list_template, {data: data, unread: unread})).toggleClass('d-none', !data.length);
        container.find('#notifications_error').toggleClass('d-none', !content.error);
        activate_tooltips(list);

        list.find('.notification_items').scrollTop(scroll);
        if (focused) {
            var element = list.find('#' + focused);
            if (element.length) {
                element.trigger('focus');
            } else if (!hovered) {
                toggle.trigger('focus');
            }
        }

        // Update title
        document.title = (unread ? "(" + unread + ") " : "") + _this.vanilla_title;

        if (!data.length) {
            bootstrap.Dropdown.getOrCreateInstance(toggle[0]).hide();
        }
    };

    this.refresh = function () {
        var _this = this;

        // Prevent race condition
        _this.stop_timer();

        $.get(_this.content_url + "?hash=" + _this.last_hash).done(function (data, textStatus, xhr) {
            if (data && (!_this.last_hash || _this.last_hash != data.hash)) {
                _this.last_hash = data.hash;
                _this.refresh_content_with({data: data.results})
            }
            _this.start_timer();
        }).fail(function (data, textStatus) {
            document.title = _this.vanilla_title;
            // Forget the hash: the list must be sent again (no 304) to replace the error
            _this.last_hash = null;
            _this.refresh_content_with({data: null, error: true});
            // contrib_message('danger', 'Une erreur est survenue pendant le chargement des notifications. Veuillez rafraichir la page.');
            console.log(data);
            console.log(textStatus);
            _this.start_timer();
        });
    };

    // Send the request of a button (mark as read or unread, delete), then refresh the list
    this.send = function(button) {
        var _this = this;
        var icon = button.find('[class*="fa-"]');

        // Already sent
        if (icon.hasClass('fa-spinner')) {
            return;
        }

        // Prevent race condition
        _this.stop_timer();

        icon.attr('class', 'fa-solid fa-spinner fa-spin');
        $.ajax({url: button.data('url'), type: button.data('method')}).fail(function (data, textStatus) {
            contrib_message('danger', 'Une erreur est survenue pendant la mise à jour des notifications.');
            console.log(data);
            console.log(textStatus);
        }).always(function () {
            // Forget the hash: the list must be drawn again, even if it did not change, to remove the spinner
            _this.last_hash = null;
            _this.refresh();
        });
    };
}
