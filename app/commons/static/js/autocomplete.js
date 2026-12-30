// Suggestions while typing (Tribute.js), given by an API that takes a "query" parameter:
//  - usernames after "@", in the textareas that have the "mention-input" class. The URL of the API is in their
//    "data-mention-url" attribute;
//  - words, in the fields that have a "data-suggest-url" attribute. With "data-suggest-multiple", the field contains
//    several words, separated by spaces.
(function () {
    "use strict";

    var MIN_CHARS = 2;  // The API only answers queries of at least 2 characters.

    function attach(field, url, options) {
        var latest = null;
        var tribute = new Tribute(Object.assign({
            lookup: "value",
            fillAttr: "value",
            menuItemLimit: 10,
            searchOpts: {pre: "<strong>", post: "</strong>"},
            // Hide the menu instead of displaying "No Match Found!".
            noMatchTemplate: function () {
                return "";
            },
            values: function (text, callback) {
                latest = text;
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
                        // A late answer to a previous query would close the menu
                        if (text !== latest) {
                            return;
                        }
                        // Suggestions are either strings, or objects with a number of uses ("data")
                        callback(data.suggestions.map(function (suggestion) {
                            return typeof suggestion === "string" ? {value: suggestion} : suggestion;
                        }));
                    })
                    .catch(function () {
                        if (text === latest) {
                            callback([]);
                        }
                    });
            },
        }, options));
        tribute.attach(field);
        // Allow other scripts to know whether the menu is open (e.g., Enter submits the minichat)
        field.tribute = tribute;
    }

    function attachMentions(field) {
        attach(field, field.dataset.mentionUrl, {
            trigger: "@",
            menuItemTemplate: function (item) {
                return "@" + item.string;
            },
        });
    }

    function attachWords(field) {
        // The browser would display its own suggestions over the menu
        field.autocomplete = "off";
        attach(field, field.dataset.suggestUrl, {
            autocompleteMode: true,
            containerClass: "tribute-container tribute-container-field",
            replaceTextSuffix: "suggestMultiple" in field.dataset ? " " : "",
            menuItemTemplate: function (item) {
                var uses = item.original.data;
                return uses === undefined ? item.string : item.string + " (" + uses + ")";
            },
        });
    }

    function init() {
        if (typeof Tribute === "undefined") {
            return;
        }
        document.querySelectorAll("textarea.mention-input[data-mention-url]").forEach(attachMentions);
        document.querySelectorAll("input[data-suggest-url]").forEach(attachWords);
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();
