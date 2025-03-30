/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.h
  * @brief          : Header for main.c file.
  *                   This file contains the common defines of the application.
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2024 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */
/* USER CODE END Header */

/* Define to prevent recursive inclusion -------------------------------------*/
#ifndef __MAIN_H
#define __MAIN_H

#ifdef __cplusplus
extern "C" {
#endif

/* Includes ------------------------------------------------------------------*/
#include "stm32g4xx_hal.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */

/* USER CODE END Includes */

/* Exported types ------------------------------------------------------------*/
/* USER CODE BEGIN ET */

/* USER CODE END ET */

/* Exported constants --------------------------------------------------------*/
/* USER CODE BEGIN EC */

/* USER CODE END EC */

/* Exported macro ------------------------------------------------------------*/
/* USER CODE BEGIN EM */

/* USER CODE END EM */

/* Exported functions prototypes ---------------------------------------------*/
void Error_Handler(void);

/* USER CODE BEGIN EFP */

/* USER CODE END EFP */

/* Private defines -----------------------------------------------------------*/
#define A_CTRL_2_Pin GPIO_PIN_2
#define A_CTRL_2_GPIO_Port GPIOE
#define A_CTRL_2_OUT_Pin GPIO_PIN_3
#define A_CTRL_2_OUT_GPIO_Port GPIOE
#define A_CTRL_3_Pin GPIO_PIN_4
#define A_CTRL_3_GPIO_Port GPIOE
#define A_CTRL_3_OUT_Pin GPIO_PIN_5
#define A_CTRL_3_OUT_GPIO_Port GPIOE
#define A_CTRL_4_Pin GPIO_PIN_6
#define A_CTRL_4_GPIO_Port GPIOE
#define A_fil_3_Pin GPIO_PIN_0
#define A_fil_3_GPIO_Port GPIOC
#define A_fil_4_Pin GPIO_PIN_1
#define A_fil_4_GPIO_Port GPIOC
#define A_fil_5_Pin GPIO_PIN_2
#define A_fil_5_GPIO_Port GPIOC
#define Heart_LED_Pin GPIO_PIN_2
#define Heart_LED_GPIO_Port GPIOF
#define A_fil_0_Pin GPIO_PIN_0
#define A_fil_0_GPIO_Port GPIOA
#define A_fil_1_Pin GPIO_PIN_1
#define A_fil_1_GPIO_Port GPIOA
#define A_fil_2_Pin GPIO_PIN_2
#define A_fil_2_GPIO_Port GPIOA
#define Error_LED_Pin GPIO_PIN_3
#define Error_LED_GPIO_Port GPIOA
#define RTC_MFP_Pin GPIO_PIN_5
#define RTC_MFP_GPIO_Port GPIOC
#define NSS_SD_Pin GPIO_PIN_0
#define NSS_SD_GPIO_Port GPIOB
#define SD_Detect_Pin GPIO_PIN_1
#define SD_Detect_GPIO_Port GPIOB
#define A_CTRL_5_Pin GPIO_PIN_7
#define A_CTRL_5_GPIO_Port GPIOE
#define A_CTRL_6_Pin GPIO_PIN_8
#define A_CTRL_6_GPIO_Port GPIOE
#define A_CTRL_7_Pin GPIO_PIN_9
#define A_CTRL_7_GPIO_Port GPIOE
#define A_fil_6_Pin GPIO_PIN_10
#define A_fil_6_GPIO_Port GPIOE
#define A_fil_7_Pin GPIO_PIN_11
#define A_fil_7_GPIO_Port GPIOE
#define A_fil_8_Pin GPIO_PIN_12
#define A_fil_8_GPIO_Port GPIOE
#define A_fil_9_Pin GPIO_PIN_13
#define A_fil_9_GPIO_Port GPIOE
#define A_fil_10_Pin GPIO_PIN_14
#define A_fil_10_GPIO_Port GPIOE
#define A_fil_11_Pin GPIO_PIN_15
#define A_fil_11_GPIO_Port GPIOE
#define NSS_TYPK0_Pin GPIO_PIN_8
#define NSS_TYPK0_GPIO_Port GPIOD
#define NSS_Ext_Pin GPIO_PIN_9
#define NSS_Ext_GPIO_Port GPIOD
#define A_fil_12_Pin GPIO_PIN_10
#define A_fil_12_GPIO_Port GPIOD
#define A_fil_13_Pin GPIO_PIN_11
#define A_fil_13_GPIO_Port GPIOD
#define NSS_WS1_Pin GPIO_PIN_12
#define NSS_WS1_GPIO_Port GPIOD
#define NSS_WS2_Pin GPIO_PIN_13
#define NSS_WS2_GPIO_Port GPIOD
#define NSS_WS3_Pin GPIO_PIN_14
#define NSS_WS3_GPIO_Port GPIOD
#define NSS_WS0_Pin GPIO_PIN_15
#define NSS_WS0_GPIO_Port GPIOD
#define NSS_RTC_Pin GPIO_PIN_6
#define NSS_RTC_GPIO_Port GPIOC
#define A_CTRL_11_Pin GPIO_PIN_7
#define A_CTRL_11_GPIO_Port GPIOC
#define A_CTRL_12_Pin GPIO_PIN_8
#define A_CTRL_12_GPIO_Port GPIOC
#define A_CTRL_13_Pin GPIO_PIN_9
#define A_CTRL_13_GPIO_Port GPIOC
#define A_CTRL_8_Pin GPIO_PIN_8
#define A_CTRL_8_GPIO_Port GPIOA
#define A_CTRL_9_Pin GPIO_PIN_9
#define A_CTRL_9_GPIO_Port GPIOA
#define A_CTRL_10_Pin GPIO_PIN_10
#define A_CTRL_10_GPIO_Port GPIOA
#define NSS_DFE_Pin GPIO_PIN_15
#define NSS_DFE_GPIO_Port GPIOA
#define NSS_TYPK1_Pin GPIO_PIN_5
#define NSS_TYPK1_GPIO_Port GPIOD
#define NSS_TYPK2_Pin GPIO_PIN_6
#define NSS_TYPK2_GPIO_Port GPIOD
#define NSS_TYPK3_Pin GPIO_PIN_7
#define NSS_TYPK3_GPIO_Port GPIOD
#define A_CTRL_0_Pin GPIO_PIN_0
#define A_CTRL_0_GPIO_Port GPIOE
#define A_CTRL_1_Pin GPIO_PIN_1
#define A_CTRL_1_GPIO_Port GPIOE

/* USER CODE BEGIN Private defines */
#define CMD0 0
#define CMD0_ARG 0x0
#define CMD0_CRC 0x94
/* USER CODE END Private defines */

#ifdef __cplusplus
}
#endif

#endif /* __MAIN_H */
