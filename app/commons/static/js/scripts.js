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

// Player of an embed, from the answer of noembed.com, or null if there is none. The iframe is created here instead of
// inserting the HTML that noembed.com returns, so that this HTML can neither run a script nor change the page.
function create_embed_player(result) {
    var html = new DOMParser().parseFromString(result.html || '', 'text/html');
    var source = $(html).find('iframe').attr('src') || '';
    if (source.startsWith('//')) { source = 'https:' + source; }
    if (!source.startsWith('https://')) { return null; }

    var player = $('<iframe>', {
        src: source,
        title: result.title || '',
        class: 'embed-player',
        loading: 'lazy',
        allow: 'encrypted-media; fullscreen; picture-in-picture',
        // YouTube refuses to play without a referrer, which the default policy of Django does not send
        referrerpolicy: 'strict-origin-when-cross-origin'
    });
    var width = Number(result.width), height = Number(result.height);
    if (width > 0 && height > 0) {
        player.css('aspect-ratio', width + ' / ' + height);
    } else if (height > 0) {
        player.css('height', height);  // audio players, as wide as the message
    }
    return player;
}

// Replace the links of the [embed] tag by a player, or by a thumbnail. The link is kept if its site is not supported by
// noembed.com, if the request fails, or in a spoiler, that a player would reveal.
function refresh_embeds(target) {
    target.find('a.oembed').not('.spoiler a').each(function () {
        var link = $(this);

        $.getJSON('https://noembed.com/embed', {url: link.attr('href')}).done(function (result) {
            var player = create_embed_player(result);
            if (player) {
                link.replaceWith(player);
            } else if (/^https:/.test(result.thumbnail_url)) {
                link.empty().append($('<img>', {src: result.thumbnail_url, alt: result.title || link.attr('href')}));
            }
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

    // Open navbar menu when hover, except on small screens: a tap also triggers this event, before the click
    var navbar = document.getElementById('navbar');
    function is_small_screen() {
        return $('#navbar .navbar-toggler').is(':visible');
    }
    $('#navbar li.dropdown').on('mouseenter', function(){
        if (!is_small_screen())
            bootstrap.Dropdown.getOrCreateInstance($(this).children('.dropdown-toggle')[0]).show();
    }).on('mouseleave', function() {
        if (!is_small_screen()) {
            var toggle = $(this).children('.dropdown-toggle')[0];
            bootstrap.Dropdown.getOrCreateInstance(toggle).hide();
            // show() gives the focus to the toggle: do not leave it highlighted.
            toggle.blur();
        }
    });

    // On small screens, the notifications and the menu of the account close the other menus when they are opened.
    // The clicks are captured, as the notifications stop their propagation.
    navbar.addEventListener('click', function (e) {
        var toggle = e.target.closest('#notifications_toggle, #account_menu > .dropdown-toggle');
        if (toggle && is_small_screen()) {
            bootstrap.Collapse.getOrCreateInstance('#navbarA-collapse', {toggle: false}).hide();
            navbar.querySelectorAll('.dropdown-toggle.show').forEach(function (other) {
                if (other !== toggle) {
                    bootstrap.Dropdown.getOrCreateInstance(other).hide();
                }
            });
        }
    }, true);

    // Ask for a confirmation before submitting a form with a .confirm-action button.
    var confirmedButton = null;
    $('#confirm-action-yes').on('click', function () {
        confirmedButton.form.requestSubmit(confirmedButton);
    });

    $('.confirm-action').on('click', function (e) {
        e.preventDefault();
        confirmedButton = this;
        bootstrap.Modal.getOrCreateInstance(document.getElementById('confirm-action')).show();
    });

    // Auto-hide navbar on scroll
    autohide_navbar(navbar);
});

