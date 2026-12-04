# Changes Made to Agents Between Training

## Base Reward Function:

$R_t = 5r_{prog} - 0.01 - 0.05 r_{prox} + r_{term}$

- $r_{prog}$: Reward based on straight line progress towards goal 
    - Magnitued of 5
- $r_{prox}$: Reward based on proximity of robot to nearest obstacle.
    - Magnitued of -0.05
- $r_{term}$: Reward for terminal state
    - +10 for success
    - -10 for collision
    - 0 for time out

## Training 1
### Changes mMde
Used based Reward function as is 

### Results:
Robot learns to reach goal frequently but collision rate never platues. 
Collision rate settles between 0 and 20. 
Collision rate was more variable for SAC than for TD3.

## Training 2
### Changes Made
Moddified term reward to be -15 for collisions

### Results 