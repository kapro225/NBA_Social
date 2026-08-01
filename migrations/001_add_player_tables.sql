-- NBA Player Integration Database Migration
-- Run this to add player-related tables to your NBA_Social database

-- 1. Player table (NBA player master data)
CREATE TABLE IF NOT EXISTS player (
  id INT PRIMARY KEY,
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 2. Player stats cache table
CREATE TABLE IF NOT EXISTS player_stats_cache (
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 3. Post-Player tag association table (many-to-many)
CREATE TABLE IF NOT EXISTS post_player_tag (
  id INT AUTO_INCREMENT PRIMARY KEY,
  post_id INT NOT NULL,
  player_id INT NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY unique_post_player (post_id, player_id),
  FOREIGN KEY (post_id) REFERENCES post(id) ON DELETE CASCADE,
  FOREIGN KEY (player_id) REFERENCES player(id) ON DELETE CASCADE,
  INDEX idx_post (post_id),
  INDEX idx_player (player_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Verify tables were created
SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES 
WHERE TABLE_SCHEMA = DATABASE() 
AND TABLE_NAME IN ('player', 'player_stats_cache', 'post_player_tag');
