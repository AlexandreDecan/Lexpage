function Notifications(container, url) {
    "use strict";

    this.timer_delay = 10;
    this.timeout_id = null;
    this.last_hash = null;
    this.touched = false;

    this.content_url = url;
    this.template = "notifications/notifications.html";

    this.container_selector = container;
    this.vanilla_title = document.title.replace(/\((\d+)\)/g,'⟨$1⟩'); // Mind "⟨" != "(";

    this.init = function() {
        var _this = this;

        var container = $(_this.container_selector);

        // The first click on a delete button asks for a second one, until something else is clicked or focused
        function cancel_confirmation() {
            container.find('.confirm').removeClass('confirm');
        }

        function close() {
            container.removeClass('open');
            container.find('.notification_list').css('min-height', '');
            cancel_confirmation();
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
            // Disable click event to prevent dropdown closing
            e.stopPropagation();
            if (!$(e.target).closest('.notification_dismiss').length) {
                cancel_confirmation();
            }
        });

        // Allow to show notifications on mouse over
        container.on('mouseenter', function () {
            // A tap also triggers this event, before the click
            if (!_this.touched) {
                container.addClass('open');
            }
        }).on('mouseleave', close).on('focusout', function (e) {
            cancel_confirmation();
            if (e.relatedTarget && !container[0].contains(e.relatedTarget)) {
                close();
            }
        });

        // On touch screens and with the keyboard, the bell opens and closes the notifications.
        // A tap elsewhere closes them too.
        container.on('click', '.dropdown-toggle', function (e) {
            e.preventDefault();
            if (_this.touched) {
                container.toggleClass('open');
            }
        }).on('keydown', '.dropdown-toggle', function (e) {
            // Not left to the click: browsers do not agree on how to tell that it comes from the keyboard
            if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                container.toggleClass('open');
            }
        });
        document.addEventListener('touchstart', function (e) {
            _this.touched = true;
            if (!container[0].contains(e.target)) {
                close();
            }
        }, {passive: true});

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

        // The elements are replaced: keep the focus, the scrolling, and the height of a list under the pointer.
        // If the list became shorter, the pointer could end up outside of it, and the list would close or stay open.
        var focused = container.find(':focus').attr('id');
        var scroll = container.find('.notification_items').scrollTop();
        var height = container.is('.open:hover') && !_this.touched ? container.find('.notification_list').outerHeight() : '';

        // The tooltip of the error is outside of the container: it has to be removed too
        container.find("[data-bs-toggle='tooltip']").each(function () {
            bootstrap.Tooltip.getOrCreateInstance(this).dispose();
        });
        container.html(nunjucks.render(_this.template, {
            data: data, unread: unread, error: content.error
        }));
        activate_tooltips(container);
        container.find('.notification_list').css('min-height', height);
        container.find('.notification_items').scrollTop(scroll);
        if (focused) {
            // The bell, if the element no longer exists
            container.find('#notifications_toggle, #' + focused).last().trigger('focus');
        }

        // Update title
        document.title = (unread ? "(" + unread + ") " : "") + _this.vanilla_title;

        if (!data.length) {
            // Close container, if needed
            container.removeClass('open');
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
