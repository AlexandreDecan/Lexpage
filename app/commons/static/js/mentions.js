// Autocompletion of @username (Tribute.js) in the textareas that have the "mention-input" class.
// The URL of the list of usernames is given by their "data-mention-url" attribute.
(function () {
    "use strict";

    var MIN_CHARS = 2;  // The API only answers queries of at least 2 characters.

    function attachMentions(field) {
        var url = field.dataset.mentionUrl;

        var tribute = new Tribute({
            trigger: "@",
            lookup: "value",
            fillAttr: "value",
            menuItemLimit: 10,
            searchOpts: {pre: "<strong>", post: "</strong>"},
            menuItemTemplate: function (item) {
                return "@" + item.string;
            },
            // Hide the menu instead of displaying "No Match Found!".
            noMatchTemplate: function () {
                return "";
            },
            values: function (text, callback) {
                if (text.length < MIN_CHARS) {
                    callback([]);
                    return;
                }
                var params = new URLSearchParams({query: text});
                fetch(url + "?" + params.toString(), {credentials: "same-origin"})
                    .then(function (response) {
                        return response.ok ? response.json() : {suggestions: []};
                    })
                    .then(function (data) {
                        callback(data.suggestions.map(function (username) {
                            return {value: username};
                        }));
                    })
                    .catch(function () {
                        callback([]);
                    });
            },
        });
        tribute.attach(field);
        // Allow other scripts to know whether the menu is open (e.g., Enter submits the minichat)
        field.tribute = tribute;
    }

    function init() {
        if (typeof Tribute === "undefined") {
            return;
        }
        document.querySelectorAll("textarea.mention-input[data-mention-url]").forEach(attachMentions);
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();
