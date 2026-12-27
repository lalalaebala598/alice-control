# Alice Control 5.2.9

## Artist profile and catalog reliability
- Fixed artist discography requests for the supported yandex-music client API.
- Added safe pagination for artist albums and singles, with deduplication.
- Preserve official artist photo variants when enriching library artist cards.
- Render artist-card image containers before portraits load, then hydrate portraits through the artist profile loader.
- Preserve release dates for newest-release ordering.
