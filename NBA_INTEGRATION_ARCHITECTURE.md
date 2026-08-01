# NBA Player Integration Architecture

## Overview
This architecture adds NBA player functionality to the social platform, enabling:
- Player autocomplete search with tagging
- Dynamic player profile pages with real-time stats
- Post-to-player associations for contextual content discovery

## Tech Stack
- **Backend**: Python Flask + SQLAlchemy ORM
- **Database**: MySQL 8.0+
- **API**: `nba_api` library (community-maintained, free, no authentication needed)
- **Frontend**: Vanilla JavaScript + Jinja2 templates

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────┐
│                    Flask Application                     │
├─────────────────────────────────────────────────────────┤
│                                                           │
│  ┌──────────────────┐      ┌──────────────────┐         │
│  │  Search Routes   │      │  Player Routes   │         │
│  │  /api/search     │      │  /player/<id>    │         │
│  └────────┬─────────┘      └────────┬─────────┘         │
│           │                         │                    │
│  ┌────────▼─────────────────────────▼─────────┐         │
│  │    NBA API Integration Module               │         │
│  │  - Player search                            │         │
│  │  - Stats fetching                           │         │
│  │  - Headers management                       │         │
│  └────────┬──────────────────────────┬────────┘         │
│           │                          │                   │
└───────────┼──────────────────────────┼───────────────────┘
            │                          │
    ┌───────▼──────────┐      ┌────────▼─────────┐
    │   NBA API        │      │   MySQL Cache    │
    │ (nba_api lib)    │      │   (Player table) │
    └──────────────────┘      └──────────────────┘
```

## Database Schema

### New Tables

#### 1. `player` - Stores NBA player data (cached from API)
```sql
CREATE TABLE player (
  id INT PRIMARY KEY,                    -- NBA API player ID
  name VARCHAR(255) NOT NULL,
  team_id INT,
  team_abbreviation VARCHAR(3),
  position VARCHAR(5),
  height_feet INT,
  height_inches INT,
  weight_pounds INT,
  jersey_number INT,
  draft_year INT,
  draft_round INT,
  draft_pick INT,
  college VARCHAR(255),
  nba_debut DATE,
  last_active_season INT,
  seasons_played INT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  INDEX idx_name (name),
  INDEX idx_team (team_id),
  FULLTEXT INDEX idx_search (name, team_abbreviation)
);
```

#### 2. `player_stats_cache` - Season average stats cache
```sql
CREATE TABLE player_stats_cache (
  id INT AUTO_INCREMENT PRIMARY KEY,
  player_id INT NOT NULL,
  season INT NOT NULL,
  minutes_played FLOAT,
  points FLOAT,
  rebounds FLOAT,
  assists FLOAT,
  steals FLOAT,
  blocks FLOAT,
  turnovers FLOAT,
  field_goal_pct FLOAT,
  three_point_pct FLOAT,
  free_throw_pct FLOAT,
  plus_minus FLOAT,
  games_played INT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY unique_player_season (player_id, season),
  FOREIGN KEY (player_id) REFERENCES player(id) ON DELETE CASCADE,
  INDEX idx_player (player_id),
  INDEX idx_season (season)
);
```

#### 3. `post_player_tag` - Links posts to players (many-to-many)
```sql
CREATE TABLE post_player_tag (
  id INT AUTO_INCREMENT PRIMARY KEY,
  post_id INT NOT NULL,
  player_id INT NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY unique_post_player (post_id, player_id),
  FOREIGN KEY (post_id) REFERENCES post(id) ON DELETE CASCADE,
  FOREIGN KEY (player_id) REFERENCES player(id) ON DELETE CASCADE,
  INDEX idx_post (post_id),
  INDEX idx_player (player_id)
);
```

## API Integration Strategy

### Headers Required (to avoid Cloudflare blocks)
```python
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'Referer': 'https://www.nba.com/',
    'Accept': 'application/json'
}
```

### Key NBA API Endpoints (via nba_api)
1. **commonallplayers** - Get list of all active NBA players
2. **playerinfo** - Get detailed player information
3. **playercareerstats** - Get career statistics
4. **playergamelog** - Get game logs
5. **playerdashboardbyyeargeneralstats** - Get season stats by year

## Caching Strategy

### Player Data Cache
- Initial load: fetch all players via `commonallplayers` and store in `player` table
- Update frequency: Once per week (NBA rosters rarely change)
- Search: Use MySQL FULLTEXT index on name + team

### Stats Cache
- Current season stats stored in `player_stats_cache`
- Update frequency: Daily during NBA season
- Strategy: Use a background job or batch job to update stats

## Frontend Components

### 1. Player Autocomplete Component (JavaScript)
- Real-time search as user types
- Debounced API calls (max 2 calls/sec)
- Show player photo, team, position
- Multi-select with visual tags

### 2. Player Profile Template
- Player header (photo, name, team, position)
- Personal stats (height, weight, jersey, drafted)
- Season statistics table
- Posts tagged with this player (from post_player_tag)

### 3. Post Creation UI
- "Tag Players" section with autocomplete
- Drag-and-drop or click to remove tags
- Optional player selection (not required)

## Implementation Phases

**Phase 1**: Database schema + basic player cache
**Phase 2**: NBA API integration module + player search
**Phase 3**: Player profile pages + stats display
**Phase 4**: Post tagging system
**Phase 5**: Frontend components (autocomplete, tagging UI)

