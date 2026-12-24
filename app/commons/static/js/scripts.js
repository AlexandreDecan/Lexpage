function activate_tooltips(target) {
    // No tooltips on touch screens (the test Modernizr's "touchevents" used to do).
    if (!('ontouchstart' in window)) {
        $(target).find("[data-bs-toggle='tooltip'], .avatar[title]").each(function () {
            bootstrap.Tooltip.getOrCreateInstance(this);
        });
    }
}

// Hide the navbar when scrolling down, show it again when scrolling up.
function autohide_navbar(navbar) {
    var previous = window.scrollY;
    var pending = false;

    window.addEventListener('scroll', function () {
        if (pending) {
            return;
        }
        pending = true;
        window.requestAnimationFrame(function () {
            var current = window.scrollY;
            var height = navbar.offsetHeight;

            if (current > previous && current >= height && !navbar.classList.contains('navbar-hidden')) {
                navbar.classList.add('navbar-hidden');
                navbar.style.top = -height + 'px';
                navbar.querySelectorAll('.dropdown-toggle.show').forEach(function (toggle) {
                    bootstrap.Dropdown.getOrCreateInstance(toggle).hide();
                });
                // The notifications open on hover, see notifications.js
                navbar.querySelectorAll('.dropdown.open').forEach(function (dropdown) {
                    dropdown.classList.remove('open');
                });
            } else if (current < previous && navbar.classList.contains('navbar-hidden')) {
                navbar.classList.remove('navbar-hidden');
                navbar.style.top = '';
            }
            previous = current;
            pending = false;
        });
    }, {passive: true});
}

function refresh_embeds(target) {
    target.find('span.embedly').each(function (i, element) {
        var embed = $(element);
        var url = embed.attr('data-url');
        var link = $('<a>', {href: url, text: url});

        $.getJSON('https://noembed.com/embed', {url: url}).done(function (result) {
            if (result.thumbnail_url) {
                embed.empty().append(
                    $('<a>', {href: url}).append(
                        $('<img>', {src: result.thumbnail_url, alt: url})
                    )
                );
            } else {
                embed.replaceWith(link);
            }
        }).fail(function () {
            embed.replaceWith(link);
        });
    });
}

function replace_invalid_avatar(inside) {
    // Replace non-existent or empty avatars
    $(inside).find("img.avatar[src='']").each(function() {
      $(this).attr("src", "/static/images/avatars/default.png");
    });
    $(inside).find("img.avatar").on("error", function () {
        $(this).off("error").attr("src", "/static/images/avatars/erreur404.png");
    });
}

function getCookie(name) {
    var cookieValue = null;
    if (document.cookie && document.cookie != '') {
        var cookies = document.cookie.split(';');
        for (var i = 0; i < cookies.length; i++) {
            var cookie = cookies[i].trim();
            // Does this cookie string begin with the name we want?
            if (cookie.substring(0, name.length + 1) == (name + '=')) {
                cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                break;
            }
        }
    }
    return cookieValue;
}

function contrib_message(msg_type, msg_content) {
    $(".contrib-messages").append(nunjucks.render("commons/contrib_message.html", { type: msg_type, message: msg_content }));
}

$(document).ready(function() {
    // Add CSRF token for ajax calls
    $.ajaxSetup({
        beforeSend: function(xhr, settings) {
            if (! (/^(GET|HEAD|OPTIONS|TRACE)$/.test(settings.type)) && !this.crossDomain) {
                xhr.setRequestHeader("X-CSRFToken", getCookie("csrftoken"));
            }
        }
    });
    // Replace empty or invalid avatar.
    replace_invalid_avatar($("body"));

    // Activate tooltips
    activate_tooltips($("body"));

    refresh_embeds($("body"));

    // Open navbar menu when hover, only if navbar is not collapsed
    $('#navbarA-collapse .dropdown-toggle').closest('li').on('mouseenter', function(){
        if (! $('#navbarA-collapse').hasClass('show'))
            bootstrap.Dropdown.getOrCreateInstance($(this).children('.dropdown-toggle')[0]).show();
    }).on('mouseleave', function() {
        if (! $('#navbarA-collapse').hasClass('show')) {
            var toggle = $(this).children('.dropdown-toggle')[0];
            bootstrap.Dropdown.getOrCreateInstance(toggle).hide();
            // show() gives the focus to the toggle: do not leave it highlighted.
            toggle.blur();
        }
    });

    var confirmActionForm = null;
    var confirmActionUrl = null;
    $('#confirm-action #confirm-action-yes').on('click', function (e) {
        if (confirmActionForm) {
            e.preventDefault();
            // submit() ignores the "formaction" attribute of the button
            if (confirmActionUrl) {
                confirmActionForm.attr('action', confirmActionUrl);
            }
            confirmActionForm[0].submit();
            confirmActionForm = null;
        }
    });

    $('.confirm-action').on('click', function (e) {
        e.preventDefault();
        var actionForm = $(this).closest('form');
        confirmActionForm = actionForm.length ? actionForm : null;
        confirmActionUrl = $(this).attr('formaction');
        var confirmButton = $('#confirm-action #confirm-action-yes');
        if (confirmActionForm) {
            confirmButton.attr('href', '#');
        } else {
            confirmButton.attr('href', $(this).attr('href'));
        }
        bootstrap.Modal.getOrCreateInstance(document.getElementById('confirm-action')).show();
    });

    // Auto-hide navbar on scroll
    autohide_navbar(document.getElementById('navbar'));
});

