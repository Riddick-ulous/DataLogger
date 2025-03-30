/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.c
  * @brief          : Main program body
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
/* Includes ------------------------------------------------------------------*/
#include "main.h"
#include "adc.h"
#include "app_fatfs.h"
#include "fdcan.h"
#include "quadspi.h"
#include "spi.h"
#include "usart.h"
#include "gpio.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */

// includes for sd-card filesystem
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */

/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */

/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

/* USER CODE BEGIN PV */

extern volatile unsigned long systime;
unsigned long time_old = 0;
char tx_buffer_UART[15] = "Hello World\n\r";
char tx_buffer_SD[250];
uint8_t RTC_Command[3];
uint8_t RTC_Data[3];
uint8_t sdreturn = 0;
uint8_t DFE_Command;
uint8_t DFE_Data[3];

uint8_t value = 0;



/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
/* USER CODE BEGIN PFP */


static void SD_Card_Test(void);

/* USER CODE END PFP */

/* Private user code ---------------------------------------------------------*/
/* USER CODE BEGIN 0 */

/* USER CODE END 0 */

/**
  * @brief  The application entry point.
  * @retval int
  */
int main(void)
{
  /* USER CODE BEGIN 1 */

  /* USER CODE END 1 */

  /* MCU Configuration--------------------------------------------------------*/

  /* Reset of all peripherals, Initializes the Flash interface and the Systick. */
  HAL_Init();

  /* USER CODE BEGIN Init */

  /* USER CODE END Init */

  /* Configure the system clock */
  SystemClock_Config();

  /* USER CODE BEGIN SysInit */

  /* USER CODE END SysInit */

  /* Initialize all configured peripherals */
  MX_GPIO_Init();
  MX_ADC1_Init();
  MX_ADC2_Init();
  MX_ADC3_Init();
  MX_ADC4_Init();
  MX_ADC5_Init();
  MX_FDCAN1_Init();
  MX_QUADSPI1_Init();
  MX_SPI3_Init();
  MX_UART5_Init();
  if (MX_FATFS_Init() != APP_OK) {
    Error_Handler();
  }
  MX_SPI1_Init();
  MX_SPI2_Init();
  /* USER CODE BEGIN 2 */

  //SD_Card_Test();

  /* USER CODE END 2 */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
  while (1)
  {
	  if((systime - time_old) >= 1000){
		  time_old = systime;
		  HAL_GPIO_TogglePin(Heart_LED_GPIO_Port, Heart_LED_Pin);
		  sdreturn = sd_init();

		  sprintf(tx_buffer_UART, "%d", sdreturn);
		  HAL_UART_Transmit(&huart5, (uint8_t*)tx_buffer_UART, strlen(tx_buffer_UART), 10);

/*
		  RTC_Command[1] = 0b10100001;
		  HAL_GPIO_WritePin(NSS_SD_GPIO_Port, NSS_SD_Pin, GPIO_PIN_RESET);
		  HAL_SPI_Transmit(&hspi3, (uint8_t *)&RTC_Command[1], 1, 10);
		  HAL_GPIO_WritePin(NSS_SD_GPIO_Port, NSS_SD_Pin, GPIO_PIN_SET);

/*

		  RTC_Command[0] = 0b00010010; //SRAM write
		  RTC_Command[1] = 0x20; // Free SRAM
		  RTC_Command[2] = 0b10000011; // data byte

		  HAL_GPIO_WritePin(NSS_RTC_GPIO_Port, NSS_RTC_Pin, GPIO_PIN_RESET);
		  /*HAL_SPI_Transmit(&hspi1, (uint8_t *)&RTC_Command[0], 1, 10);
		  HAL_SPI_Transmit(&hspi1, (uint8_t *)&RTC_Command[1], 1, 10);
		  HAL_SPI_Transmit(&hspi1, (uint8_t *)&RTC_Command[2], 1, 10);*/
		  /*
		  HAL_SPI_Transmit(&hspi1, (uint8_t *)&RTC_Command, sizeof(RTC_Command), 10);
		  HAL_GPIO_WritePin(NSS_RTC_GPIO_Port, NSS_RTC_Pin, GPIO_PIN_SET);

		  HAL_Delay(6);

		  RTC_Command[0] = 0b00010011; //SRAM read
		  RTC_Command[1] = 0x20; // Free SRAM
		  RTC_Command[2] = 0xFF; // empty byte

		  HAL_GPIO_WritePin(NSS_RTC_GPIO_Port, NSS_RTC_Pin, GPIO_PIN_RESET);
		  /*HAL_SPI_Transmit(&hspi1, (uint8_t *)&RTC_Command[0], 1, 10);
		  HAL_SPI_Transmit(&hspi1, (uint8_t *)&RTC_Command[1], 1, 10);
		  HAL_SPI_Transmit(&hspi1, (uint8_t *)&RTC_Command[2], 1, 10);*/
		  /*
		  HAL_SPI_TransmitReceive(&hspi1, (uint8_t *)&RTC_Command, RTC_Data, sizeof(RTC_Command), 10);
		  HAL_GPIO_WritePin(NSS_RTC_GPIO_Port, NSS_RTC_Pin, GPIO_PIN_SET);
		  // write Data to DFC

		  sprintf(tx_buffer_UART, "%d", RTC_Data[2]);
		  HAL_UART_Transmit(&huart5, (uint8_t*)tx_buffer_UART, strlen(tx_buffer_UART), 10);

		  RTC_Command[0] = 0b00010011; //SRAM read
		  RTC_Command[1] = 0x01; // Free SRAM
		  RTC_Command[2] = 0xFF; // empty byte


		  HAL_GPIO_WritePin(NSS_RTC_GPIO_Port, NSS_RTC_Pin, GPIO_PIN_RESET);
		 		  /*HAL_SPI_Transmit(&hspi1, (uint8_t *)&RTC_Command[0], 1, 10);
		 		  HAL_SPI_Transmit(&hspi1, (uint8_t *)&RTC_Command[1], 1, 10);
		 		  HAL_SPI_Transmit(&hspi1, (uint8_t *)&RTC_Command[2], 1, 10);*/
		  /*
		 HAL_SPI_TransmitReceive(&hspi1, (uint8_t *)&RTC_Command, RTC_Data, sizeof(RTC_Command), 10);
		 HAL_GPIO_WritePin(NSS_RTC_GPIO_Port, NSS_RTC_Pin, GPIO_PIN_SET);

		sprintf(tx_buffer_UART, "%d", RTC_Data[2]);
		HAL_UART_Transmit(&huart5, (uint8_t*)tx_buffer_UART, strlen(tx_buffer_UART), 10);

		  // DFE SPI comm
		  //DFE_Command = 0b00001000 ; //SRAM read
		  /*
		  HAL_GPIO_WritePin(NSS_DFE_GPIO_Port, NSS_DFE_Pin, GPIO_PIN_RESET);
		  HAL_SPI_Transmit(&hspi2, (uint8_t *)&DFE_Command, 1, 10);
		  HAL_GPIO_WritePin(NSS_DFE_GPIO_Port, NSS_DFE_Pin, GPIO_PIN_SET);
		  PB15 anscheinend defekt, daher funktion aktuell nicht nutzbar
		   */

	  }
  }
    /* USER CODE END WHILE */

    /* USER CODE BEGIN 3 */
  /* USER CODE END 3 */
}

/**
  * @brief System Clock Configuration
  * @retval None
  */
void SystemClock_Config(void)
{
  RCC_OscInitTypeDef RCC_OscInitStruct = {0};
  RCC_ClkInitTypeDef RCC_ClkInitStruct = {0};

  /** Configure the main internal regulator output voltage
  */
  HAL_PWREx_ControlVoltageScaling(PWR_REGULATOR_VOLTAGE_SCALE1_BOOST);

  /** Initializes the RCC Oscillators according to the specified parameters
  * in the RCC_OscInitTypeDef structure.
  */
  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSE;
  RCC_OscInitStruct.HSEState = RCC_HSE_ON;
  RCC_OscInitStruct.PLL.PLLState = RCC_PLL_ON;
  RCC_OscInitStruct.PLL.PLLSource = RCC_PLLSOURCE_HSE;
  RCC_OscInitStruct.PLL.PLLM = RCC_PLLM_DIV1;
  RCC_OscInitStruct.PLL.PLLN = 21;
  RCC_OscInitStruct.PLL.PLLP = RCC_PLLP_DIV2;
  RCC_OscInitStruct.PLL.PLLQ = RCC_PLLQ_DIV4;
  RCC_OscInitStruct.PLL.PLLR = RCC_PLLR_DIV2;
  if (HAL_RCC_OscConfig(&RCC_OscInitStruct) != HAL_OK)
  {
    Error_Handler();
  }

  /** Initializes the CPU, AHB and APB buses clocks
  */
  RCC_ClkInitStruct.ClockType = RCC_CLOCKTYPE_HCLK|RCC_CLOCKTYPE_SYSCLK
                              |RCC_CLOCKTYPE_PCLK1|RCC_CLOCKTYPE_PCLK2;
  RCC_ClkInitStruct.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  RCC_ClkInitStruct.AHBCLKDivider = RCC_SYSCLK_DIV1;
  RCC_ClkInitStruct.APB1CLKDivider = RCC_HCLK_DIV16;
  RCC_ClkInitStruct.APB2CLKDivider = RCC_HCLK_DIV2;

  if (HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_4) != HAL_OK)
  {
    Error_Handler();
  }
}

/* USER CODE BEGIN 4 */

static void sd_assert_cs(void){
	uint8_t STUFF = 0xff;
	HAL_SPI_Transmit(&hspi3, (uint8_t *)&STUFF, 1, 10);
	HAL_GPIO_WritePin(NSS_SD_GPIO_Port, NSS_SD_Pin, GPIO_PIN_RESET);
	HAL_SPI_Transmit(&hspi3, (uint8_t *)&STUFF, 1, 10);
}

static void sd_deassert_cs(void){
	uint8_t STUFF = 0xff;
	HAL_SPI_Transmit(&hspi3, (uint8_t *)&STUFF, 1, 10);
	HAL_GPIO_WritePin(NSS_SD_GPIO_Port, NSS_SD_Pin, GPIO_PIN_SET);
	HAL_SPI_Transmit(&hspi3, (uint8_t *)&STUFF, 1, 10);
}

static void sd_command(uint8_t cmd, uint32_t arg, uint8_t crc){
	uint8_t arg_tx =0;
	// Transmit command
	cmd = cmd | 0x40;
	HAL_SPI_Transmit(&hspi3, (uint8_t *)&cmd, 1, 10);

	// Transmit argument
	arg_tx = arg >> 24;
	HAL_SPI_Transmit(&hspi3, (uint8_t *)&arg_tx , 1, 10);
	arg_tx = arg >> 16;
	HAL_SPI_Transmit(&hspi3, (uint8_t *)&arg_tx, 1, 10);
	arg_tx = arg >> 8;
	HAL_SPI_Transmit(&hspi3, (uint8_t *)&arg_tx, 1, 10);
	arg_tx = arg;
	HAL_SPI_Transmit(&hspi3, (uint8_t *)&arg_tx, 1, 10);

	// Transmit CRC
	crc = crc | 0x01;
	HAL_SPI_Transmit(&hspi3, (uint8_t *)&crc, 1, 10);
}

static uint8_t sd_read_response1(void){
	uint8_t i = 0, response = 0xff;
	uint8_t STUFF = 0xff;
	// Keep polling until actual data received
	while(response == 0xff){
		HAL_SPI_TransmitReceive(&hspi3, (uint8_t *)&STUFF, (uint8_t *)&response, 1,10);
		i++;

		// If no data received for 16 bytes, break
		if(i > 16) break;
	}
	return response;
}

int sd_init(void){
	uint8_t SD_Response[5]; // array to hold response
	uint8_t cmdAttempts = 0;
	uint8_t STUFF = 0xff;
	// Send 80 clock cycles to synchronize
	// The card must be deselected during this time
	sd_deassert_cs();
	for(uint8_t i = 0; i < 10; i++) HAL_SPI_Transmit(&hspi3, (uint8_t *)&STUFF, 1, 10);


	// Send CMD0 (GO_IDLE_STATE) - R1 response
	// Resets the SD Memory Card
	// Argument is 0×00 for the reset command, pre-calculated checksum
	while(SD_Response[0] != 0x01){
		// Assert chip select
		sd_assert_cs();

		// Send CMD0
		sd_command(CMD0, CMD0_ARG, CMD0_CRC);

		// Read R1 response
		SD_Response[0] = sd_read_response1();

		// Send some dummy clocks after GO_IDLE_STATE
		// Deassert chip select
		sd_deassert_cs();

		cmdAttempts++;

		if(cmdAttempts > 10){
			HAL_GPIO_WritePin(NSS_SD_GPIO_Port, NSS_SD_Pin, GPIO_PIN_SET);
			return 2;
		}
	}

	return 1;
}

static void UART_Print(char* str)
{
    HAL_UART_Transmit(&huart5, (uint8_t *) str, strlen(str), 100);
}

static void SD_Card_Test(void)
{
  FATFS FatFs;
  FIL Fil;
  FRESULT FR_Status;
  FATFS *FS_Ptr;
  UINT RWC, WWC; // Read/Write Word Counter
  DWORD FreeClusters;
  uint32_t TotalSize, FreeSpace;
  char RW_Buffer[200];
  do
  {
    //------------------[ Mount The SD Card ]--------------------
    FR_Status = f_mount(&FatFs, "", 1);
    if (FR_Status != FR_OK)
    {
      sprintf(tx_buffer_SD, "Error! While Mounting SD Card, Error Code: (%i)\r\n", FR_Status);
      UART_Print(tx_buffer_SD);
      break;
    }
    sprintf(tx_buffer_SD, "SD Card Mounted Successfully! \r\n\n");
    UART_Print(tx_buffer_SD);
    //------------------[ Get & Print The SD Card Size & Free Space ]--------------------
    f_getfree("", &FreeClusters, &FS_Ptr);
    TotalSize = (uint32_t)((FS_Ptr->n_fatent - 2) * FS_Ptr->csize * 0.5);
    FreeSpace = (uint32_t)(FreeClusters * FS_Ptr->csize * 0.5);
    sprintf(tx_buffer_SD, "Total SD Card Size: %lu Bytes\r\n", TotalSize);
    UART_Print(tx_buffer_SD);
    sprintf(tx_buffer_SD, "Free SD Card Space: %lu Bytes\r\n\n", FreeSpace);
    UART_Print(tx_buffer_SD);
    //------------------[ Open A Text File For Write & Write Data ]--------------------
    //Open the file
    FR_Status = f_open(&Fil, "TextFileWrite.txt", FA_WRITE | FA_READ | FA_CREATE_ALWAYS);
    if(FR_Status != FR_OK)
    {
      sprintf(tx_buffer_SD, "Error! While Creating/Opening A New Text File, Error Code: (%i)\r\n", FR_Status);
      UART_Print(tx_buffer_SD);
      break;
    }
    sprintf(tx_buffer_SD, "Text File Created & Opened! Writing Data To The Text File..\r\n\n");
    UART_Print(tx_buffer_SD);
    // (1) Write Data To The Text File [ Using f_puts() Function ]
    f_puts("Hello! From STM32 To SD Card Over SPI, Using f_puts()\n", &Fil);
    // (2) Write Data To The Text File [ Using f_write() Function ]
    strcpy(RW_Buffer, "Hello! From STM32 To SD Card Over SPI, Using f_write()\r\n");
    f_write(&Fil, RW_Buffer, strlen(RW_Buffer), &WWC);
    // Close The File
    f_close(&Fil);
    //------------------[ Open A Text File For Read & Read Its Data ]--------------------
    // Open The File
    FR_Status = f_open(&Fil, "TextFileWrite.txt", FA_READ);
    if(FR_Status != FR_OK)
    {
      sprintf(tx_buffer_SD, "Error! While Opening (TextFileWrite.txt) File For Read.. \r\n");
      UART_Print(tx_buffer_SD);
      break;
    }
    // (1) Read The Text File's Data [ Using f_gets() Function ]
    f_gets(RW_Buffer, sizeof(RW_Buffer), &Fil);
    sprintf(tx_buffer_SD, "Data Read From (TextFileWrite.txt) Using f_gets():%s", RW_Buffer);
    UART_Print(tx_buffer_SD);
    // (2) Read The Text File's Data [ Using f_read() Function ]
    f_read(&Fil, RW_Buffer, f_size(&Fil), &RWC);
    sprintf(tx_buffer_SD, "Data Read From (TextFileWrite.txt) Using f_read():%s", RW_Buffer);
    UART_Print(tx_buffer_SD);
    // Close The File
    f_close(&Fil);
    sprintf(tx_buffer_SD, "File Closed! \r\n\n");
    UART_Print(tx_buffer_SD);
    //------------------[ Open An Existing Text File, Update Its Content, Read It Back ]--------------------
    // (1) Open The Existing File For Write (Update)
    FR_Status = f_open(&Fil, "TextFileWrite.txt", FA_OPEN_EXISTING | FA_WRITE);
    FR_Status = f_lseek(&Fil, f_size(&Fil)); // Move The File Pointer To The EOF (End-Of-File)
    if(FR_Status != FR_OK)
    {
      sprintf(tx_buffer_SD, "Error! While Opening (TextFileWrite.txt) File For Update.. \r\n");
      UART_Print(tx_buffer_SD);
      break;
    }
    // (2) Write New Line of Text Data To The File
    FR_Status = f_puts("This New Line Was Added During Update!\r\n", &Fil);
    f_close(&Fil);
    memset(RW_Buffer,'\0',sizeof(RW_Buffer)); // Clear The Buffer
    // (3) Read The Contents of The Text File After The Update
    FR_Status = f_open(&Fil, "TextFileWrite.txt", FA_READ); // Open The File For Read
    f_read(&Fil, RW_Buffer, f_size(&Fil), &RWC);
    sprintf(tx_buffer_SD, "Data Read From (TextFileWrite.txt) After Update:%s", RW_Buffer);
    UART_Print(tx_buffer_SD);
    f_close(&Fil);
    //------------------[ Delete The Text File ]--------------------
    // Delete The File
    /*
    FR_Status = f_unlink(TextFileWrite.txt);
    if (FR_Status != FR_OK){
        sprintf(tx_buffer_SD, "Error! While Deleting The (TextFileWrite.txt) File.. \r\n");
        UART_Print(tx_buffer_SD);
    }
    */
  } while(0);
  //------------------[ Test Complete! Unmount The SD Card ]--------------------
  FR_Status = f_mount(NULL, "", 0);
  if (FR_Status != FR_OK)
  {
      sprintf(tx_buffer_SD, "Error! While Un-mounting SD Card, Error Code: (%i)\r\n", FR_Status);
      UART_Print(tx_buffer_SD);
  } else{
      sprintf(tx_buffer_SD, "SD Card Un-mounted Successfully! \r\n");
      UART_Print(tx_buffer_SD);
  }
}



/* USER CODE END 4 */

/**
  * @brief  This function is executed in case of error occurrence.
  * @retval None
  */
void Error_Handler(void)
{
  /* USER CODE BEGIN Error_Handler_Debug */
  /* User can add his own implementation to report the HAL error return state */
  __disable_irq();
  while (1)
  {

  }
  /* USER CODE END Error_Handler_Debug */
}

#ifdef  USE_FULL_ASSERT
/**
  * @brief  Reports the name of the source file and the source line number
  *         where the assert_param error has occurred.
  * @param  file: pointer to the source file name
  * @param  line: assert_param error line source number
  * @retval None
  */
void assert_failed(uint8_t *file, uint32_t line)
{
  /* USER CODE BEGIN 6 */
  /* User can add his own implementation to report the file name and line number,
     ex: printf("Wrong parameters value: file %s on line %d\r\n", file, line) */
  /* USER CODE END 6 */
}
#endif /* USE_FULL_ASSERT */
