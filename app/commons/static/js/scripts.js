// Because MS sucks...
if (navigator.userAgent.match(/IEMobile\/10\.0/)) {
  var msViewportStyle = document.createElement('style')
  msViewportStyle.appendChild(
    document.createTextNode(
      '@-ms-viewport{width:auto!important}'
    )
  )
  document.querySelector('head').appendChild(msViewportStyle)
}

function activate_tooltips(target) {
    if (!Modernizr.touchevents) {
        $(target).find("[data-toggle='tooltip']").tooltip();
        $(target).find(".avatar[title]").tooltip();
    }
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
            var cookie = jQuery.trim(cookies[i]);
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
        if (! $('#navbarA-collapse').hasClass('in'))                
            $(this).addClass('open');
    }).on('mouseleave', function() {
        if (! $('#navbarA-collapse').hasClass('in')) 
            $(this).removeClass('open');
    });

    var confirmActionForm = null;
    $('#confirm-action #confirm-action-yes').on('click', function (e) {
        if (confirmActionForm) {
            e.preventDefault();
            confirmActionForm[0].submit();
            confirmActionForm = null;
        }
    });

    $('.confirm-action').on('click', function (e) {
        e.preventDefault();
        var actionForm = $(this).closest('form');
        confirmActionForm = actionForm.length ? actionForm : null;
        var confirmButton = $('#confirm-action #confirm-action-yes');
        if (confirmActionForm) {
            confirmButton.attr('href', '#');
        } else {
            confirmButton.attr('href', $(this).attr('href'));
        }
        $('#confirm-action').modal('show');
    });

    // Auto-hide navbar on scroll
    $(".navbar-fixed-top").autoHidingNavbar({showOnBottom: false});
});

